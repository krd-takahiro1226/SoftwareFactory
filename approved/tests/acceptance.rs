use cucumber::{then, when, World};

#[derive(Debug, Default, World)]
struct Sum(i32);

#[when(expr = "I add {int} and {int}")]
fn add(world: &mut Sum, a: i32, b: i32) {
    world.0 = arithmetic::add(a, b);
}

#[then(expr = "the sum is {int}")]
fn check(world: &mut Sum, expected: i32) {
    assert_eq!(world.0, expected);
}

fn main() {
    let suite = Sum::cucumber().fail_on_skipped();
    futures::executor::block_on(suite.run_and_exit("tests/features"));
}
