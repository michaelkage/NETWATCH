use std::{
    collections::BTreeMap,
    io::{self, IsTerminal, Write},
    net::SocketAddr,
    sync::Arc,
    time::{Duration, Instant},
};

use clap::{Parser, ValueEnum};
use netwatch_core::{
    DnsResolverConfig, ProbeEngine, ProbeEngineConfig, ProbeProtocol, ProbeSample, ProbeTarget,
    TargetStatistics, run_targets,
};
use serde_json::json;
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

#[derive(Debug, Clone, Copy, ValueEnum)]
enum OutputFormat {
    /// Select the dashboard for a terminal and JSON Lines for pipes.
    Auto,
    /// Continuously redraw a compact terminal dashboard.
    Terminal,
    /// Emit one JSON object per probe.
    Json,
}

#[derive(Debug, Parser)]
#[command(name = "netwatch-rs", version, about = "Native asynchronous NETWATCH monitor")]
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
    /// Probes per target; 0 runs until Ctrl+C. Defaults to continuous in a terminal, one-shot in a pipe.
    #[arg(long)]
    count: Option<usize>,
    /// Explicit UDP DNS resolver address.
    #[arg(long, default_value = "1.1.1.1:53")]
    resolver: SocketAddr,
    /// Output format. Auto chooses a dashboard for terminals and JSON Lines for pipes.
    #[arg(long, value_enum, default_value_t = OutputFormat::Auto)]
    output: OutputFormat,
}

#[derive(Debug)]
struct TargetRow {
    protocol: &'static str,
    latest: Option<netwatch_core::ProbeResult>,
    statistics: TargetStatistics,
}

fn protocol_name(protocol: ProbeProtocol) -> &'static str {
    match protocol {
        ProbeProtocol::Tcp => "tcp",
        ProbeProtocol::Dns => "dns",
        ProbeProtocol::Https => "https",
        ProbeProtocol::Icmp => "icmp",
    }
}

fn terminal_enabled(format: OutputFormat) -> bool {
    match format {
        OutputFormat::Terminal => true,
        OutputFormat::Json => false,
        OutputFormat::Auto => io::stdout().is_terminal(),
    }
}

fn render_dashboard(rows: &BTreeMap<String, TargetRow>, started: Instant, interval: Duration) {
    let mut stdout = io::stdout().lock();
    let online = rows.values().filter(|row| row.latest.as_ref().is_some_and(|r| r.success)).count();
    let confirmed = rows.values().filter(|row| row.latest.is_some()).count();
    let _ = write!(
        stdout,
        "\x1b[2J\x1b[H\x1b[1;36mNETWATCH\x1b[0m  /  RUST ENGINE  /  LIVE\n         Uptime {:>6}s   Targets {:>3}   Online {:>3}   Interval {:>4}s\n\n",
        started.elapsed().as_secs(),
        rows.len(),
        online,
        interval.as_secs()
    );
    let _ = writeln!(
        stdout,
        "{:<34} {:<6} {:<10} {:>9} {:>7} {:>9} {:>9}",
        "TARGET", "TYPE", "STATE", "LAST", "LOSS", "AVG", "P95"
    );
    let _ = writeln!(stdout, "{}", "─".repeat(91));
    for (target, row) in rows {
        let snapshot = row.statistics.snapshot();
        let (state, color, last) = match row.latest.as_ref() {
            Some(result) if result.success => (
                "ONLINE",
                "\x1b[1;32m",
                result.latency_ms.map(|v| format!("{v:.1} ms")).unwrap_or_else(|| "—".into()),
            ),
            Some(_) => ("OFFLINE", "\x1b[1;31m", "—".into()),
            None => ("WAITING", "\x1b[2;37m", "—".into()),
        };
        let target = if target.chars().count() > 34 {
            format!("{}…", target.chars().take(33).collect::<String>())
        } else {
            target.clone()
        };
        let avg = snapshot.average_ms.map(|v| format!("{v:.1} ms")).unwrap_or_else(|| "—".into());
        let p95 = snapshot.p95_ms.map(|v| format!("{v:.1} ms")).unwrap_or_else(|| "—".into());
        let _ = writeln!(
            stdout,
            "{:<34} {:<6} {color}{:<10}\x1b[0m {:>9} {:>6.1}% {:>9} {:>9}",
            target,
            row.protocol,
            state,
            last,
            snapshot.loss_percent,
            avg,
            p95
        );
    }
    let _ = writeln!(
        stdout,
        "\n\x1b[2m{} of {} targets have returned a result. Ctrl+C to stop.\x1b[0m",
        confirmed,
        rows.len()
    );
    let _ = stdout.flush();
}

fn emit_json(result: &netwatch_core::ProbeResult) {
    let mut stdout = io::stdout().lock();
    let _ = writeln!(
        stdout,
        "{}",
        json!({
            "target": result.target,
            "protocol": protocol_name(result.protocol),
            "timestamp_ms": result.timestamp_ms,
            "success": result.success,
            "latency_ms": result.latency_ms,
            "error": result.error,
        })
    );
    let _ = stdout.flush();
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    if args.timeout_ms == 0
        || args.interval_seconds == 0
        || args.concurrency == 0
        || args.concurrency > 1024
    {
        return Err(io::Error::other(
            "timeout and interval must be positive; concurrency must be between 1 and 1024",
        )
        .into());
    }

    let targets = args
        .target
        .iter()
        .map(|raw| {
            ProbeTarget::parse(raw)
                .map_err(|error| io::Error::other(format!("{raw}: {error}")))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let mut seen = std::collections::HashSet::with_capacity(targets.len());
    let targets: Vec<_> = targets
        .into_iter()
        .filter(|target| seen.insert(target.display()))
        .collect();
    if targets.is_empty() {
        return Err("at least one valid target is required".into());
    }

    let terminal = terminal_enabled(args.output);
    let count = args.count.unwrap_or(if terminal { 0 } else { 1 });
    let expected = if count == 0 {
        None
    } else {
        Some(count.saturating_mul(targets.len()))
    };
    let timeout = Duration::from_millis(args.timeout_ms);
    let interval = Duration::from_secs(args.interval_seconds);
    let mut rows = BTreeMap::new();
    for target in &targets {
        rows.insert(
            target.display(),
            TargetRow {
                protocol: protocol_name(target.protocol()),
                latest: None,
                statistics: TargetStatistics::default(),
            },
        );
    }

    let engine = Arc::new(ProbeEngine::new(ProbeEngineConfig {
        timeout,
        interval,
        max_concurrency: args.concurrency,
        dns: DnsResolverConfig {
            nameserver: args.resolver,
            timeout,
        },
    })?);
    let (sender, mut receiver) =
        mpsc::channel(args.concurrency.saturating_mul(2).clamp(2, 4096));
    let cancellation = CancellationToken::new();
    let runner = tokio::spawn(run_targets(
        engine,
        targets,
        sender,
        cancellation.clone(),
    ));

    let signal_token = cancellation.clone();
    let signal = tokio::spawn(async move {
        let _ = tokio::signal::ctrl_c().await;
        signal_token.cancel();
    });

    let started = Instant::now();
    if terminal {
        render_dashboard(&rows, started, interval);
    }
    let mut received = 0_usize;
    while expected.is_none_or(|limit| received < limit) {
        tokio::select! {
            _ = cancellation.cancelled() => break,
            result = receiver.recv() => {
                let Some(result) = result else { break };
                if terminal {
                    if let Some(row) = rows.get_mut(&result.target) {
                        let sample = match result.latency_ms {
                            Some(latency) if result.success => ProbeSample::success(result.timestamp_ms, latency),
                            _ => ProbeSample::failure(result.timestamp_ms),
                        };
                        row.statistics.add(sample);
                        row.latest = Some(result);
                    }
                    render_dashboard(&rows, started, interval);
                } else {
                    emit_json(&result);
                }
                received += 1;
            }
        }
    }

    cancellation.cancel();
    signal.abort();
    runner.await?;
    Ok(())
}
