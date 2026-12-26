//! JNI adapter for the shared NETWATCH Rust probe engine.
//!
//! Android's Kotlin service owns connectivity, power policy, scheduling, notifications
//! and system DNS. This adapter executes bounded TCP and HTTPS checks on worker threads.

use std::{
    net::SocketAddr,
    sync::OnceLock,
    time::Duration,
};

use jni::{
    JNIEnv,
    objects::{JClass, JString},
    sys::{jlong, jstring},
};
use netwatch_core::{DnsResolverConfig, ProbeEngine, ProbeEngineConfig, ProbeProtocol, ProbeTarget};
use tokio::runtime::{Builder, Runtime};
use tokio_util::sync::CancellationToken;

static RUNTIME: OnceLock<Result<Runtime, String>> = OnceLock::new();

fn runtime() -> Result<&'static Runtime, String> {
    match RUNTIME.get_or_init(|| {
        Builder::new_multi_thread()
            .worker_threads(2)
            .max_blocking_threads(2)
            .enable_all()
            .build()
            .map_err(|error| format!("could not start Rust runtime: {error}"))
    }) {
        Ok(runtime) => Ok(runtime),
        Err(error) => Err(error.clone()),
    }
}

fn probe(target: &str, timeout_ms: jlong) -> String {
    let target = match ProbeTarget::parse(target) {
        Ok(target) => target,
        Err(error) => return format!("ERR:invalid target: {error}"),
    };
    if !matches!(target.protocol(), ProbeProtocol::Tcp | ProbeProtocol::Https) {
        return "ERR:Android system DNS checks stay on the native resolver".into();
    }
    let timeout = Duration::from_millis(timeout_ms.clamp(250, 10_000) as u64);
    let config = ProbeEngineConfig {
        timeout,
        interval: Duration::from_secs(60),
        max_concurrency: 2,
        dns: DnsResolverConfig {
            nameserver: SocketAddr::from(([1, 1, 1, 1], 53)),
            timeout: timeout.min(Duration::from_secs(2)),
        },
    };
    let engine = match ProbeEngine::new(config) {
        Ok(engine) => engine,
        Err(error) => return format!("ERR:could not create probe engine: {error}"),
    };
    let cancellation = CancellationToken::new();
    match runtime().and_then(|runtime| {
        runtime.block_on(engine.probe_once(&target, &cancellation)).map_err(|error| error.to_string())
    }) {
        Ok(elapsed) => format!("OK:{:.3}", elapsed.as_secs_f64() * 1_000.0),
        Err(error) => format!("ERR:{error}"),
    }
}

#[unsafe(no_mangle)]
pub extern "system" fn Java_com_michaelkage_netwatch_RustProbeBridge_nativeProbe(
    mut env: JNIEnv<'_>,
    _class: JClass<'_>,
    target: JString<'_>,
    timeout_ms: jlong,
) -> jstring {
    let target: String = match env.get_string(&target) {
        Ok(value) => value.into(),
        Err(_) => return std::ptr::null_mut(),
    };
    let response = probe(&target, timeout_ms);
    env.new_string(response)
        .map(|value| value.into_raw())
        .unwrap_or_else(|_| std::ptr::null_mut())
}