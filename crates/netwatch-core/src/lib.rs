//! Platform-independent NETWATCH domain types and rolling statistics.
mod statistics;
mod target;

pub use statistics::{ProbeSample, StatisticsSnapshot, TargetStatistics};
pub use target::{ProbeProtocol, ProbeTarget, TargetParseError};
