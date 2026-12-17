pub struct MetricCounter {
    pub count: u64,
}

pub fn increment_counter(counter: &mut MetricCounter, delta: u64) -> u64 {
    if delta > 0 {
        counter.count += delta;
    }
    counter.count
}
