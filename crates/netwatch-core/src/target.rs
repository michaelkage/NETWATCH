use std::{net::IpAddr, num::NonZeroU16};
use url::Url;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ProbeProtocol { Tcp, Dns, Https }

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ProbeTarget {
    protocol: ProbeProtocol,
    host: String,
    port: Option<NonZeroU16>,
    path: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TargetParseError {
    Empty, UnsupportedScheme, InvalidHost, InvalidPort, InvalidUrl,
    CredentialsNotAllowed, FragmentNotAllowed,
}

impl std::fmt::Display for TargetParseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::Empty => "a monitoring target is required",
            Self::UnsupportedScheme => "supported schemes are tcp://, dns:// and https://",
            Self::InvalidHost => "target contains an invalid hostname or IP address",
            Self::InvalidPort => "port must be between 1 and 65535",
            Self::InvalidUrl => "invalid HTTPS URL",
            Self::CredentialsNotAllowed => "credentials are not allowed in monitoring URLs",
            Self::FragmentNotAllowed => "URL fragments are not allowed",
        })
    }
}
impl std::error::Error for TargetParseError {}

impl ProbeTarget {
    /// Legacy host[:port] means TCP with port 443 when omitted.
    pub fn parse(input: &str) -> Result<Self, TargetParseError> {
        let value = input.trim();
        if value.is_empty() { return Err(TargetParseError::Empty); }

        if let Some(host) = value.strip_prefix("dns://") {
            if host.contains('/') || host.contains('?') || host.contains('#') {
                return Err(TargetParseError::InvalidUrl);
            }
            validate_host(host)?;
            return Ok(Self {
                protocol: ProbeProtocol::Dns,
                host: host.trim_end_matches('.').to_ascii_lowercase(),
                port: None, path: None,
            });
        }

        if value.starts_with("https://") {
            let url = Url::parse(value).map_err(|_| TargetParseError::InvalidUrl)?;
            if url.scheme() != "https" || url.host_str().is_none() {
                return Err(TargetParseError::InvalidUrl);
            }
            if !url.username().is_empty() || url.password().is_some() {
                return Err(TargetParseError::CredentialsNotAllowed);
            }
            if url.fragment().is_some() { return Err(TargetParseError::FragmentNotAllowed); }
            let host = url.host_str().ok_or(TargetParseError::InvalidHost)?.to_owned();
            validate_host(&host)?;
            let port = NonZeroU16::new(url.port_or_known_default().ok_or(TargetParseError::InvalidPort)?)
                .ok_or(TargetParseError::InvalidPort)?;
            let mut path = url.path().to_owned();
            if let Some(query) = url.query() { path.push('?'); path.push_str(query); }
            return Ok(Self { protocol: ProbeProtocol::Https, host, port: Some(port), path: Some(path) });
        }

        let raw = value.strip_prefix("tcp://").unwrap_or(value);
        if raw.contains("://") || raw.contains('/') || raw.contains('?') || raw.contains('#') {
            return Err(TargetParseError::UnsupportedScheme);
        }
        let (host, port) = parse_host_port(raw)?;
        validate_host(host)?;
        let port = NonZeroU16::new(port).ok_or(TargetParseError::InvalidPort)?;
        Ok(Self {
            protocol: ProbeProtocol::Tcp,
            host: host.trim_matches(['[', ']']).to_ascii_lowercase(),
            port: Some(port), path: None,
        })
    }

    pub fn protocol(&self) -> ProbeProtocol { self.protocol }
    pub fn host(&self) -> &str { &self.host }
    pub fn port(&self) -> Option<NonZeroU16> { self.port }
    pub fn path(&self) -> Option<&str> { self.path.as_deref() }

    pub fn display(&self) -> String {
        match self.protocol {
            ProbeProtocol::Dns => format!("dns://{}", self.host),
            ProbeProtocol::Https => {
                let port = self.port.filter(|p| p.get() != 443)
                    .map(|p| format!(":{p}")).unwrap_or_default();
                format!("https://{}{port}{}", self.host, self.path.as_deref().unwrap_or("/"))
            }
            ProbeProtocol::Tcp => {
                let host = if self.host.contains(':') { format!("[{}]", self.host) } else { self.host.clone() };
                format!("{}:{}", host, self.port.expect("TCP target has a port"))
            }
        }
    }
}

fn parse_host_port(value: &str) -> Result<(&str, u16), TargetParseError> {
    if let Some(rest) = value.strip_prefix('[') {
        let (host, suffix) = rest.split_once(']').ok_or(TargetParseError::InvalidHost)?;
        let port = if suffix.is_empty() { 443 } else {
            suffix.strip_prefix(':').ok_or(TargetParseError::InvalidPort)?
                .parse::<u16>().map_err(|_| TargetParseError::InvalidPort)?
        };
        return Ok((host, port));
    }
    if value.matches(':').count() == 1 {
        let (host, raw) = value.rsplit_once(':').ok_or(TargetParseError::InvalidHost)?;
        return Ok((host, raw.parse::<u16>().map_err(|_| TargetParseError::InvalidPort)?));
    }
    Ok((value, 443))
}

fn validate_host(host: &str) -> Result<(), TargetParseError> {
    if host.is_empty() || host.len() > 253 || host.chars().any(char::is_whitespace) {
        return Err(TargetParseError::InvalidHost);
    }
    if host.parse::<IpAddr>().is_ok() { return Ok(()); }
    let name = host.strip_suffix('.').unwrap_or(host);
    if name.is_empty() || !name.split('.').all(|label| {
        !label.is_empty() && label.len() <= 63 && !label.starts_with('-') && !label.ends_with('-')
            && label.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-')
    }) { return Err(TargetParseError::InvalidHost); }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn legacy_host_defaults_to_tcp_443() {
        let t = ProbeTarget::parse("Example.COM").unwrap();
        assert_eq!(t.protocol(), ProbeProtocol::Tcp);
        assert_eq!(t.host(), "example.com");
        assert_eq!(t.port().unwrap().get(), 443);
    }
    #[test] fn parses_explicit_port_and_ipv6() {
        assert_eq!(ProbeTarget::parse("tcp://example.com:8443").unwrap().port().unwrap().get(), 8443);
        let t = ProbeTarget::parse("[2001:db8::1]:443").unwrap();
        assert_eq!(t.host(), "2001:db8::1");
        assert_eq!(t.display(), "[2001:db8::1]:443");
    }
    #[test] fn parses_dns_and_https() {
        assert_eq!(ProbeTarget::parse("dns://example.com").unwrap().protocol(), ProbeProtocol::Dns);
        let t = ProbeTarget::parse("https://example.com/status?full=1").unwrap();
        assert_eq!(t.protocol(), ProbeProtocol::Https);
        assert_eq!(t.path(), Some("/status?full=1"));
    }
    #[test] fn rejects_invalid_inputs() {
        for input in ["", "host:0", "host:65536", "host..", "-bad.test", "ftp://example.com"] {
            assert!(ProbeTarget::parse(input).is_err(), "accepted {input}");
        }
        assert_eq!(ProbeTarget::parse("https://user:secret@example.com"), Err(TargetParseError::CredentialsNotAllowed));
        assert_eq!(ProbeTarget::parse("https://example.com/#fragment"), Err(TargetParseError::FragmentNotAllowed));
    }
}
