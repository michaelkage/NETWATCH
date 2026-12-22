use std::{collections::HashSet, net::SocketAddr, sync::Arc, time::Duration};

use clap::Parser;
use netwatch_core::{
    DnsResolverConfig, ProbeEngine, ProbeEngineConfig, ProbeProtocol, ProbeTarget, run_targets,
};
use serde_json::json;
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

#[derive(Debug, Parser)]
#[command(name = "netwatch-rs", version, about = "Native asynchronous NETWATCH probe runner")]
struct Args {
    /// Monitoring targets. Repeat for multiple independent targets.
    #[arg(short, long, required = true)]
    target: Vec<String>,
    /// Probe timeout in milliseconds.
    #[arg(long, default_value_t = 3000)]
    timeout_ms: u64,
    /// Delay after each target's previous probe completes.
    #[arg(long, default_value_t = 5)]
    interval_seconds: u64,
    /// Maximum simultaneous probes across all targets.
    #[arg(long, default_value_t = 32)]
    concurrency: usize,
    /// Probes per target; 0 runs until Ctrl+C.
    #[arg(long, default_value_t = 1)]
    count: usize,
    /// Explicit UDP DNS resolver address.
    #[arg(long, default_value = "1.1.1.1:53")]
    resolver: SocketAddr,
}

fn protocol_name(protocol: ProbeProtocol) -> &'static str {
    match protocol {
        ProbeProtocol::Tcp => "tcp",
        ProbeProtocol::Dns => "dns",
        ProbeProtocol::Https => "https",
        ProbeProtocol::Icmp => "icmp",
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    if args.timeout_ms == 0 || args.interval_seconds == 0 || args.concurrency == 0 || args.concurrency > 1024 {
        return Err(std::io::Error::other(
            "timeout and interval must be positive; concurrency must be between 1 and 1024",
        ).into());
    }
    let targets = args.target.iter()
        .map(|raw| ProbeTarget::parse(raw).map_err(|error| std::io::Error::other(format!("{raw}: {error}"))))
        .collect::<Result<Vec<_>, _>>()?;
    if targets.is_empty() {
        return Err("at least one valid target is required".into());
    }
    let mut seen = HashSet::with_capacity(targets.len());
    let targets: Vec<_> = targets
        .into_iter()
        .filter(|target| seen.insert(target.display()))
        .collect();

    let timeout = Duration::from_millis(args.timeout_ms);
    let interval = Duration::from_secs(args.interval_seconds);
    let engine = Arc::new(ProbeEngine::new(ProbeEngineConfig {
        timeout,
        interval,
        max_concurrency: args.concurrency,
        dns: DnsResolverConfig { nameserver: args.resolver, timeout },
    })?);
    let expected = if args.count == 0 { None } else { Some(args.count.saturating_mul(targets.len())) };
    let (sender, mut receiver) = mpsc::channel(args.concurrency.saturating_mul(2).clamp(2, 4096));
    let cancellation = CancellationToken::new();
    let runner = tokio::spawn(run_targets(engine, targets, interval, sender, cancellation.clone()));

    let signal_token = cancellation.clone();
    let signal = tokio::spawn(async move {
        let _ = tokio::signal::ctrl_c().await;
        signal_token.cancel();
    });

    let mut received = 0_usize;
    while expected.is_none_or(|limit| received < limit) {
        tokio::select! {
            _ = cancellation.cancelled() => break,
            result = receiver.recv() => {
                let Some(result) = result else { break };
                println!("{}", json!({
                    "target": result.target,
                    "protocol": protocol_name(result.protocol),
                    "timestamp_ms": result.timestamp_ms,
                    "success": result.success,
                    "latency_ms": result.latency_ms,
                    "error": result.error,
                }));
                received += 1;
            }
        }
    }
    cancellation.cancel();
    signal.abort();
    runner.await?;
    Ok(())
}
