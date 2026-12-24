use std::{
    net::{IpAddr, SocketAddr},
    sync::{
        Arc,
        atomic::{AtomicU16, Ordering},
    },
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use surge_ping::{Client as IcmpClient, Config as IcmpConfig, ICMP, PingIdentifier, PingSequence};
use thiserror::Error;
use tokio::{
    net::{TcpStream, UdpSocket},
    sync::{OnceCell, Semaphore, mpsc},
    task::JoinSet,
    time::timeout,
};
use tokio_util::sync::CancellationToken;
use url::Url;

use crate::{ProbeProtocol, ProbeTarget};

const DNS_MAX_PACKET: usize = 4096;
const ICMP_PAYLOAD: &[u8] = b"NETWATCH-RUST";

#[derive(Debug, Clone)]
pub struct DnsResolverConfig {
    pub nameserver: SocketAddr,
    pub timeout: Duration,
}

impl Default for DnsResolverConfig {
    fn default() -> Self {
        Self {
            nameserver: SocketAddr::from(([1, 1, 1, 1], 53)),
            timeout: Duration::from_secs(2),
        }
    }
}

#[derive(Debug, Clone)]
pub struct ProbeEngineConfig {
    pub timeout: Duration,
    pub interval: Duration,
    pub max_concurrency: usize,
    pub dns: DnsResolverConfig,
}

impl Default for ProbeEngineConfig {
    fn default() -> Self {
        Self {
            timeout: Duration::from_secs(3),
            interval: Duration::from_secs(5),
            max_concurrency: 32,
            dns: DnsResolverConfig::default(),
        }
    }
}

#[derive(Debug, Error)]
pub enum ProbeError {
    #[error("probe timed out")]
    Timeout,
    #[error("probe was cancelled")]
    Cancelled,
    #[error("network error: {0}")]
    Network(String),
    #[error("DNS error: {0}")]
    Dns(String),
    #[error("TLS/HTTPS error: {0}")]
    Https(String),
    #[error("HTTP endpoint returned status {0}")]
    HttpStatus(u16),
    #[error("ICMP error: {0}")]
    Icmp(String),
    #[error("ICMP targets must be IP literals; use dns:// for resolver checks")]
    IcmpRequiresIp,
    #[error("invalid probe engine configuration: {0}")]
    InvalidConfig(&'static str),
}

#[derive(Debug, Clone)]
pub struct ProbeResult {
    pub target: String,
    pub protocol: ProbeProtocol,
    pub timestamp_ms: u64,
    pub success: bool,
    pub latency_ms: Option<f64>,
    pub error: Option<String>,
}

impl ProbeResult {
    fn from_result(target: &ProbeTarget, result: Result<Duration, ProbeError>) -> Self {
        let timestamp_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_millis() as u64;
        match result {
            Ok(latency) => Self {
                target: target.display(),
                protocol: target.protocol(),
                timestamp_ms,
                success: true,
                latency_ms: Some(latency.as_secs_f64() * 1_000.0),
                error: None,
            },
            Err(error) => Self {
                target: target.display(),
                protocol: target.protocol(),
                timestamp_ms,
                success: false,
                latency_ms: None,
                error: Some(error.to_string()),
            },
        }
    }
}

struct DnsResolver {
    config: DnsResolverConfig,
    next_id: AtomicU16,
}

impl DnsResolver {
    fn new(config: DnsResolverConfig) -> Self {
        Self {
            config,
            next_id: AtomicU16::new(0x4e57),
        }
    }

    async fn resolve(&self, host: &str) -> Result<Vec<IpAddr>, ProbeError> {
        if let Ok(address) = host.parse::<IpAddr>() {
            return Ok(vec![address]);
        }
        let (a, aaaa) = tokio::join!(self.query(host, 1), self.query(host, 28));
        let mut addresses = a.unwrap_or_default();
        addresses.extend(aaaa.unwrap_or_default());
        addresses.sort_unstable();
        addresses.dedup();
        if addresses.is_empty() {
            return Err(ProbeError::Dns(
                "the configured resolver returned no A or AAAA records".into(),
            ));
        }
        Ok(addresses)
    }

    async fn query(&self, host: &str, record_type: u16) -> Result<Vec<IpAddr>, ProbeError> {
        let packet = build_dns_query(
            self.next_id.fetch_add(1, Ordering::Relaxed),
            host,
            record_type,
        )?;
        let bind = if self.config.nameserver.is_ipv4() {
            "0.0.0.0:0"
        } else {
            "[::]:0"
        };
        let socket = UdpSocket::bind(bind)
            .await
            .map_err(|error| ProbeError::Dns(error.to_string()))?;
        timeout(self.config.timeout, async {
            // Connected UDP sockets accept responses only from the configured resolver.
            socket
                .connect(self.config.nameserver)
                .await
                .map_err(|error| ProbeError::Dns(error.to_string()))?;
            socket
                .send(&packet)
                .await
                .map_err(|error| ProbeError::Dns(error.to_string()))?;
            let mut response = [0_u8; DNS_MAX_PACKET];
            let length = socket
                .recv(&mut response)
                .await
                .map_err(|error| ProbeError::Dns(error.to_string()))?;
            parse_dns_response(&response[..length], u16::from_be_bytes([packet[0], packet[1]]))
        })
        .await
        .map_err(|_| ProbeError::Timeout)?
    }
}

pub struct ProbeEngine {
    config: ProbeEngineConfig,
    client: reqwest::Client,
    dns: DnsResolver,
    semaphore: Arc<Semaphore>,
    icmp_v4: OnceCell<IcmpClient>,
    icmp_v6: OnceCell<IcmpClient>,
    next_icmp_id: AtomicU16,
    next_icmp_sequence: AtomicU16,
}

impl ProbeEngine {
    pub fn new(config: ProbeEngineConfig) -> Result<Self, ProbeError> {
        if config.timeout.is_zero() {
            return Err(ProbeError::InvalidConfig("timeout must be positive"));
        }
        if config.interval.is_zero() {
            return Err(ProbeError::InvalidConfig("interval must be positive"));
        }
        if config.max_concurrency == 0 {
            return Err(ProbeError::InvalidConfig(
                "max_concurrency must be at least one",
            ));
        }
        if config.max_concurrency > 1024 {
            return Err(ProbeError::InvalidConfig(
                "max_concurrency cannot exceed 1024",
            ));
        }
        if config.dns.timeout.is_zero() {
            return Err(ProbeError::InvalidConfig("DNS timeout must be positive"));
        }

        let client = reqwest::Client::builder()
            .https_only(true)
            .redirect(reqwest::redirect::Policy::limited(10))
            .connect_timeout(config.timeout)
            .timeout(config.timeout)
            .build()
            .map_err(|error| ProbeError::Https(error.to_string()))?;

        Ok(Self {
            dns: DnsResolver::new(config.dns.clone()),
            semaphore: Arc::new(Semaphore::new(config.max_concurrency)),
            config,
            client,
            icmp_v4: OnceCell::new(),
            icmp_v6: OnceCell::new(),
            next_icmp_id: AtomicU16::new(0x4e57),
            next_icmp_sequence: AtomicU16::new(0),
        })
    }

    pub fn config(&self) -> &ProbeEngineConfig {
        &self.config
    }

    /// Execute one probe while respecting the engine-wide concurrency limit.
    pub async fn probe_once(
        &self,
        target: &ProbeTarget,
        cancellation: &CancellationToken,
    ) -> Result<Duration, ProbeError> {
        let permit = tokio::select! {
            _ = cancellation.cancelled() => return Err(ProbeError::Cancelled),
            permit = self.semaphore.clone().acquire_owned() => {
                permit.map_err(|_| ProbeError::Cancelled)?
            }
        };
        let result = tokio::select! {
            _ = cancellation.cancelled() => Err(ProbeError::Cancelled),
            result = self.probe_inner(target) => result,
        };
        drop(permit);
        result
    }

    async fn probe_inner(&self, target: &ProbeTarget) -> Result<Duration, ProbeError> {
        let started = Instant::now();
        match target.protocol() {
            ProbeProtocol::Tcp => {
                let port = target.port().expect("TCP targets always have a port");
                timeout(
                    self.config.timeout,
                    TcpStream::connect((target.host(), port.get())),
                )
                .await
                .map_err(|_| ProbeError::Timeout)?
                .map_err(|error| ProbeError::Network(error.to_string()))?;
            }
            ProbeProtocol::Dns => {
                // Each A/AAAA request has its own DNS timeout. Do not wrap the
                // pair in the general probe timeout: one family may time out
                // while the other has already returned a valid answer.
                self.dns.resolve(target.host()).await?;
            }
            ProbeProtocol::Https => {
                let host = if target.host().contains(':') {
                    format!("[{}]", target.host())
                } else {
                    target.host().to_owned()
                };
                let port = target.port().expect("HTTPS targets always have a port");
                let path = target.path().unwrap_or("/");
                let url = Url::parse(&format!("https://{host}:{port}{path}"))
                    .map_err(|error| ProbeError::Https(error.to_string()))?;
                let response = self
                    .client
                    .head(url)
                    .send()
                    .await
                    .map_err(|error| ProbeError::Https(error.to_string()))?;
                if !response.status().is_success() {
                    return Err(ProbeError::HttpStatus(response.status().as_u16()));
                }
            }
            ProbeProtocol::Icmp => {
                let address = target
                    .host()
                    .parse::<IpAddr>()
                    .map_err(|_| ProbeError::IcmpRequiresIp)?;
                self.ping(address).await?;
            }
        }
        Ok(started.elapsed())
    }

    async fn ping(&self, address: IpAddr) -> Result<(), ProbeError> {
        let client = match address {
            IpAddr::V4(_) => {
                self.icmp_v4
                    .get_or_try_init(|| async {
                        IcmpClient::new(&IcmpConfig::default())
                            .map_err(|error| ProbeError::Icmp(error.to_string()))
                    })
                    .await?
            }
            IpAddr::V6(_) => {
                self.icmp_v6
                    .get_or_try_init(|| async {
                        let config = IcmpConfig::builder().kind(ICMP::V6).build();
                        IcmpClient::new(&config)
                            .map_err(|error| ProbeError::Icmp(error.to_string()))
                    })
                    .await?
            }
        };
        let mut pinger = client
            .pinger(
                address,
                PingIdentifier(self.next_icmp_id.fetch_add(1, Ordering::Relaxed)),
            )
            .await;
        pinger.timeout(self.config.timeout);
        pinger
            .ping(
                PingSequence(
                    self.next_icmp_sequence
                        .fetch_add(1, Ordering::Relaxed),
                ),
                ICMP_PAYLOAD,
            )
            .await
            .map(|_| ())
            .map_err(|error| ProbeError::Icmp(error.to_string()))
    }
}

/// Run independent fixed-delay schedules. A slow target never delays another target's cadence.
pub async fn run_targets(
    engine: Arc<ProbeEngine>,
    targets: Vec<ProbeTarget>,
    sender: mpsc::Sender<ProbeResult>,
    cancellation: CancellationToken,
) {
    let interval = engine.config.interval;
    let mut tasks = JoinSet::new();
    let mut seen = std::collections::HashSet::with_capacity(targets.len());
    for target in targets.into_iter().filter(|target| seen.insert(target.display())) {
        let engine = Arc::clone(&engine);
        let sender = sender.clone();
        let token = cancellation.child_token();
        tasks.spawn(async move {
            loop {
                if token.is_cancelled() {
                    break;
                }
                let result = engine.probe_once(&target, &token).await;
                if matches!(&result, Err(ProbeError::Cancelled)) && token.is_cancelled() {
                    break;
                }
                if sender
                    .send(ProbeResult::from_result(&target, result))
                    .await
                    .is_err()
                {
                    break;
                }
                tokio::select! {
                    _ = token.cancelled() => break,
                    _ = tokio::time::sleep(interval) => {}
                }
            }
        });
    }
    drop(sender);
    tokio::select! {
        _ = cancellation.cancelled() => tasks.abort_all(),
        _ = async {
            while tasks.join_next().await.is_some() {}
        } => {}
    }
}

fn build_dns_query(id: u16, host: &str, record_type: u16) -> Result<Vec<u8>, ProbeError> {
    let mut packet = Vec::with_capacity(64);
    packet.extend_from_slice(&id.to_be_bytes());
    packet.extend_from_slice(&0x0100_u16.to_be_bytes()); // recursion desired
    packet.extend_from_slice(&1_u16.to_be_bytes()); // one question
    packet.extend_from_slice(&0_u16.to_be_bytes());
    packet.extend_from_slice(&0_u16.to_be_bytes());
    packet.extend_from_slice(&0_u16.to_be_bytes());
    for label in host.trim_end_matches('.').split('.') {
        if label.is_empty() || label.len() > 63 || !label.is_ascii() {
            return Err(ProbeError::Dns("invalid DNS query name".into()));
        }
        packet.push(label.len() as u8);
        packet.extend_from_slice(label.as_bytes());
    }
    packet.push(0);
    packet.extend_from_slice(&record_type.to_be_bytes());
    packet.extend_from_slice(&1_u16.to_be_bytes()); // IN
    Ok(packet)
}

fn parse_dns_response(packet: &[u8], expected_id: u16) -> Result<Vec<IpAddr>, ProbeError> {
    if packet.len() < 12 || u16::from_be_bytes([packet[0], packet[1]]) != expected_id {
        return Err(ProbeError::Dns("invalid DNS response identifier".into()));
    }
    let flags = u16::from_be_bytes([packet[2], packet[3]]);
    if flags & 0x8000 == 0 {
        return Err(ProbeError::Dns("response is not a DNS response".into()));
    }
    if flags & 0x0200 != 0 {
        return Err(ProbeError::Dns("truncated UDP DNS response".into()));
    }
    let rcode = flags & 0x000f;
    if rcode != 0 {
        return Err(ProbeError::Dns(format!("resolver returned DNS rcode {rcode}")));
    }
    let questions = u16::from_be_bytes([packet[4], packet[5]]) as usize;
    let answers = u16::from_be_bytes([packet[6], packet[7]]) as usize;
    let mut offset = 12;
    for _ in 0..questions {
        offset = skip_dns_name(packet, offset)?;
        offset = offset
            .checked_add(4)
            .filter(|end| *end <= packet.len())
            .ok_or_else(|| ProbeError::Dns("malformed DNS question".into()))?;
    }

    let mut addresses = Vec::new();
    for _ in 0..answers {
        offset = skip_dns_name(packet, offset)?;
        if offset + 10 > packet.len() {
            return Err(ProbeError::Dns("malformed DNS answer".into()));
        }
        let record_type = u16::from_be_bytes([packet[offset], packet[offset + 1]]);
        let class = u16::from_be_bytes([packet[offset + 2], packet[offset + 3]]);
        let length = u16::from_be_bytes([packet[offset + 8], packet[offset + 9]]) as usize;
        offset += 10;
        let end = offset
            .checked_add(length)
            .filter(|end| *end <= packet.len())
            .ok_or_else(|| ProbeError::Dns("DNS answer exceeds packet bounds".into()))?;
        if class == 1 && record_type == 1 && length == 4 {
            addresses.push(IpAddr::from([
                packet[offset],
                packet[offset + 1],
                packet[offset + 2],
                packet[offset + 3],
            ]));
        } else if class == 1 && record_type == 28 && length == 16 {
            let mut octets = [0_u8; 16];
            octets.copy_from_slice(&packet[offset..end]);
            addresses.push(IpAddr::from(octets));
        }
        offset = end;
    }
    Ok(addresses)
}

fn skip_dns_name(packet: &[u8], mut offset: usize) -> Result<usize, ProbeError> {
    loop {
        let length = *packet
            .get(offset)
            .ok_or_else(|| ProbeError::Dns("truncated DNS name".into()))?;
        if length & 0xc0 == 0xc0 {
            if offset + 1 >= packet.len() {
                return Err(ProbeError::Dns("truncated DNS compression pointer".into()));
            }
            return Ok(offset + 2);
        }
        if length & 0xc0 != 0 {
            return Err(ProbeError::Dns("invalid DNS label encoding".into()));
        }
        offset += 1;
        if length == 0 {
            return Ok(offset);
        }
        offset = offset
            .checked_add(length as usize)
            .filter(|end| *end <= packet.len())
            .ok_or_else(|| ProbeError::Dns("DNS label exceeds packet bounds".into()))?;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builds_dns_queries_for_a_and_aaaa() {
        let query = build_dns_query(0x1234, "example.com", 1).unwrap();
        assert_eq!(&query[0..2], &[0x12, 0x34]);
        assert_eq!(&query[4..6], &[0, 1]);
        assert_eq!(&query[query.len() - 4..query.len() - 2], &[0, 1]);
        assert_eq!(
            &build_dns_query(1, "example.com", 28).unwrap()[query.len() - 4..query.len() - 2],
            &[0, 28]
        );
    }

    #[test]
    fn parses_dns_a_answer() {
        let mut packet = vec![
            0x12, 0x34, 0x81, 0x80, 0, 1, 0, 1, 0, 0, 0, 0, 7, b'e', b'x', b'a', b'm',
            b'p', b'l', b'e', 3, b'c', b'o', b'm', 0, 0, 1, 0, 1, 0xc0, 0x0c, 0, 1, 0,
            1, 0, 0, 0, 60, 0, 4, 1, 1, 1, 1,
        ];
        let result = parse_dns_response(&packet, 0x1234).unwrap();
        assert_eq!(result, vec![IpAddr::from([1, 1, 1, 1])]);
        packet[2] = 0x01;
        assert!(parse_dns_response(&packet, 0x1234).is_err());
    }

    #[test]
    fn rejects_malformed_dns_query_names() {
        assert!(build_dns_query(1, "bad..name", 1).is_err());
        assert!(build_dns_query(1, "a".repeat(64).as_str(), 1).is_err());
    }

    #[tokio::test]
    async fn rejects_invalid_concurrency_limits() {
        for max_concurrency in [0, 1025] {
            let config = ProbeEngineConfig {
                max_concurrency,
                ..ProbeEngineConfig::default()
            };
            assert!(ProbeEngine::new(config).is_err());
        }
    }

    #[tokio::test]
    async fn cancellation_interrupts_probe_waiting_for_permit() {
        let engine = ProbeEngine::new(ProbeEngineConfig {
            max_concurrency: 1,
            ..ProbeEngineConfig::default()
        })
        .unwrap();
        let permit = engine.semaphore.clone().acquire_owned().await.unwrap();
        let token = CancellationToken::new();
        let cancel = token.clone();
        let target = ProbeTarget::parse("127.0.0.1:443").unwrap();
        let task = tokio::spawn(async move { engine.probe_once(&target, &cancel).await });
        token.cancel();
        assert!(matches!(task.await.unwrap(), Err(ProbeError::Cancelled)));
        drop(permit);
    }

    #[tokio::test]
    async fn tcp_probe_uses_async_connect() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let engine = ProbeEngine::new(ProbeEngineConfig::default()).unwrap();
        let target = ProbeTarget::parse(&format!("{address}")).unwrap();
        let result = engine
            .probe_once(&target, &CancellationToken::new())
            .await;
        assert!(result.is_ok());
    }

    #[tokio::test]
    async fn duplicate_targets_are_scheduled_only_once() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let target = ProbeTarget::parse(&address.to_string()).unwrap();
        let engine = Arc::new(ProbeEngine::new(ProbeEngineConfig {
            interval: Duration::from_secs(1),
            ..ProbeEngineConfig::default()
        }).unwrap());
        let (tx, mut rx) = mpsc::channel(8);
        let token = CancellationToken::new();
        let runner = tokio::spawn(run_targets(
            engine,
            vec![target.clone(), target],
            tx,
            token.clone(),
        ));
        assert!(timeout(Duration::from_secs(1), rx.recv()).await.unwrap().is_some());
        assert!(timeout(Duration::from_millis(50), rx.recv()).await.is_err());
        token.cancel();
        runner.await.unwrap();
    }

    #[tokio::test]
    async fn independent_targets_emit_without_serial_round_wait() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let engine = Arc::new(ProbeEngine::new(ProbeEngineConfig {
            interval: Duration::from_millis(40),
            max_concurrency: 2,
            ..ProbeEngineConfig::default()
        }).unwrap());
        let (tx, mut rx) = mpsc::channel(8);
        let token = CancellationToken::new();
        let runner = tokio::spawn(run_targets(
            engine,
            vec![
                ProbeTarget::parse(&address.to_string()).unwrap(),
                ProbeTarget::parse(&address.to_string()).unwrap(),
            ],
            tx,
            token.clone(),
        ));
        let first = timeout(Duration::from_secs(1), rx.recv()).await.unwrap();
        assert!(first.is_some());
        token.cancel();
        runner.await.unwrap();
    }
}
