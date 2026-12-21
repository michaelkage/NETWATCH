use std::collections::VecDeque;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ProbeSample { pub timestamp_ms: u64, pub latency_ms: Option<f64> }
impl ProbeSample {
    pub fn success(timestamp_ms: u64, latency_ms: f64) -> Self { Self { timestamp_ms, latency_ms: Some(latency_ms) } }
    pub fn failure(timestamp_ms: u64) -> Self { Self { timestamp_ms, latency_ms: None } }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct StatisticsSnapshot {
    pub sent: usize, pub received: usize, pub lost: usize, pub loss_percent: f64,
    pub average_ms: Option<f64>, pub minimum_ms: Option<f64>, pub maximum_ms: Option<f64>,
    pub p50_ms: Option<f64>, pub p95_ms: Option<f64>, pub jitter_ms: Option<f64>,
}

#[derive(Debug, Clone)]
pub struct TargetStatistics { samples: VecDeque<ProbeSample>, capacity: usize }

impl TargetStatistics {
    pub fn new(capacity: usize) -> Self {
        assert!(capacity > 0, "statistics window must be non-zero");
        Self { samples: VecDeque::with_capacity(capacity), capacity }
    }
    pub fn add(&mut self, sample: ProbeSample) {
        if self.samples.len() == self.capacity { self.samples.pop_front(); }
        self.samples.push_back(sample);
    }
    pub fn len(&self) -> usize { self.samples.len() }
    pub fn is_empty(&self) -> bool { self.samples.is_empty() }

    pub fn snapshot(&self) -> StatisticsSnapshot {
        let sent = self.samples.len();
        let mut values: Vec<f64> = self.samples.iter().filter_map(|s| s.latency_ms)
            .filter(|v| v.is_finite() && *v >= 0.0).collect();
        let received = values.len();
        let lost = sent.saturating_sub(received);
        if values.is_empty() {
            return StatisticsSnapshot {
                sent, received, lost, loss_percent: if sent == 0 { 0.0 } else { 100.0 },
                average_ms: None, minimum_ms: None, maximum_ms: None,
                p50_ms: None, p95_ms: None, jitter_ms: None,
            };
        }
        values.sort_unstable_by(f64::total_cmp);
        let sum: f64 = values.iter().sum();
        let percentile = |p: f64| values[((values.len() - 1) as f64 * p).round() as usize];
        let mut previous: Option<f64> = None;
        let mut delta_sum = 0.0;
        let mut delta_count = 0usize;
        for sample in &self.samples {
            if let Some(value) = sample.latency_ms.filter(|v| v.is_finite() && *v >= 0.0) {
                if let Some(last) = previous { delta_sum += (value - last).abs(); delta_count += 1; }
                previous = Some(value);
            }
        }
        StatisticsSnapshot {
            sent, received, lost, loss_percent: lost as f64 * 100.0 / sent as f64,
            average_ms: Some(sum / received as f64),
            minimum_ms: Some(values[0]), maximum_ms: Some(values[values.len() - 1]),
            p50_ms: Some(percentile(0.50)), p95_ms: Some(percentile(0.95)),
            jitter_ms: (delta_count > 0).then_some(delta_sum / delta_count as f64),
        }
    }
}
impl Default for TargetStatistics { fn default() -> Self { Self::new(120) } }

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn computes_loss_and_latency_metrics() {
        let mut s = TargetStatistics::new(10);
        s.add(ProbeSample::success(1, 10.0)); s.add(ProbeSample::failure(2)); s.add(ProbeSample::success(3, 20.0));
        let r = s.snapshot();
        assert_eq!((r.sent, r.received, r.lost), (3, 2, 1));
        assert!((r.loss_percent - 33.333333).abs() < 0.001);
        assert_eq!(r.average_ms, Some(15.0));
        assert_eq!(r.minimum_ms, Some(10.0)); assert_eq!(r.maximum_ms, Some(20.0));
        assert_eq!(r.jitter_ms, Some(10.0));
    }
    #[test] fn window_is_bounded() {
        let mut s = TargetStatistics::new(2);
        s.add(ProbeSample::success(1, 10.0)); s.add(ProbeSample::success(2, 20.0)); s.add(ProbeSample::failure(3));
        let r = s.snapshot();
        assert_eq!(r.sent, 2); assert_eq!(r.received, 1); assert_eq!(r.loss_percent, 50.0);
    }
    #[test] fn empty_window_is_safe() {
        let r = TargetStatistics::default().snapshot();
        assert_eq!(r.sent, 0); assert_eq!(r.loss_percent, 0.0); assert_eq!(r.average_ms, None);
    }
}
