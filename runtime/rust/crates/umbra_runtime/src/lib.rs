//! Umbra native runtime.
//!
//! Placeholder crate for the VM executor. The real interpreter will be
//! exported to Python through PyO3 as `umbra_runtime`. Until then this crate
//! exists so the Rust workspace builds and tests on every platform.

/// Return the runtime crate version.
pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[cfg(test)]
mod tests {
    use super::version;

    #[test]
    fn version_is_non_empty() {
        assert!(!version().is_empty());
    }
}
