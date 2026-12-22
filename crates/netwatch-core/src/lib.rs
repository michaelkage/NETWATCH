//! Platform-independent NETWATCH domain types, probe providers and scheduling.
mod engine;
mod statistics;
mod target;

pub use engine::{
    DnsResolverConfig, ProbeEngine, ProbeEngineConfig, ProbeError, ProbeResult,
    run_targets,
};
pub use statistics::{ProbeSample, StatisticsSnapshot, TargetStatistics};
pub use target::{ProbeProtocol, ProbeTarget, TargetParseError};
