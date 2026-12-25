use criterion::{black_box, criterion_group, criterion_main, Criterion};
use netwatch_core::{ProbeSample, ProbeTarget, TargetStatistics};

fn target_parsing(c: &mut Criterion) {
    let mut group = c.benchmark_group("target_parse");
    for target in [
        "1.1.1.1:443",
        "tcp://example.com:8443",
        "dns://example.com",
        "https://example.com/health?verbose=1",
        "icmp://[2606:4700:4700::1111]",
    ] {
        group.bench_function(target, |b| {
            b.iter(|| ProbeTarget::parse(black_box(target)).unwrap())
        });
    }
    group.finish();
}

fn rolling_statistics(c: &mut Criterion) {
    c.bench_function("statistics_add_120_samples", |b| {
        b.iter_batched(
            TargetStatistics::default,
            |mut stats| {
                for index in 0..120_u64 {
                    stats.add(ProbeSample::success(index, 12.5 + (index % 17) as f64));
                }
                black_box(stats.snapshot())
            },
            criterion::BatchSize::SmallInput,
        )
    });
    let mut stats = TargetStatistics::default();
    for index in 0..120_u64 {
        stats.add(ProbeSample::success(index, 12.5 + (index % 17) as f64));
    }
    c.bench_function("statistics_snapshot_120_samples", |b| {
        b.iter(|| black_box(stats.snapshot()))
    });
}

criterion_group!(benches, target_parsing, rolling_statistics);
criterion_main!(benches);
