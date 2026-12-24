//! Fixed synthetic sample set for the Windows cross-process test.
//! Uses only this process's PID. No game, mod host, controller or network.
#[path = "../src/channel.rs"]
mod channel;
use channel::{Channel, WORDS};
use std::io::{self, BufRead, Write};

fn main() {
    let mut c = Channel::open().expect("private replay channel");
    let mut input = io::stdin().lock().lines();
    for i in 0..64u32 {
        if !matches!(input.next(), Some(Ok(line)) if line=="next") {
            break;
        }
        let mut f = [0; WORDS];
        f[3] = 1;
        f[4] = if i < 41 { 1 } else { 2 };
        f[5] = if i < 50 { 1000 } else { 850 };
        f[6] = 1000;
        f[7..11].copy_from_slice(&[75, 100, 90, 100]);
        f[11..16].copy_from_slice(&[100, 200, 67, 5, 1]);
        f[16] = u32::from((12..=16).contains(&i));
        f[17] = if i >= 50 { 31 } else { 0 };
        f[18] = u32::from(i >= 50);
        f[19] = 1;
        f[20] = if i < 10 {
            800
        } else if i < 11 {
            720
        } else {
            660
        };
        f[21] = 800;
        f[22] = u32::from(i >= 10);
        f[23] = u32::from(i >= 10);
        f[24] = if i >= 21 { 5800 } else { 0 };
        f[25] = u32::from(i >= 33);
        f[26] = i % 10;
        f[27] = (i + 1) % 10;
        f[58] = 1;
        if i >= 24 {
            f[11..16].copy_from_slice(&[0, 300, 0, 51, 3]);
        }
        let main = match i {
            2..=8 => [20_030500, (i - 2) * 16, 115],
            9 => [20_030505, 0, 350],
            14 => [19210, 0, 190],
            19 => [692_040040, 0, 320],
            25..=29 => [44_036010, (i - 25) * 16, 82],
            30..=31 => [44_036020, (i - 30) * 16, 250],
            32 => [44_036000, 0, 100],
            _ => [0, 0, 0],
        };
        let slot = 28 + 3 * (i % 10) as usize;
        f[slot..slot + 3].copy_from_slice(&main);
        if (38..=40).contains(&i) {
            f = [0; WORDS];
            f[3] = if i == 40 { 3 } else { 2 };
        }
        c.publish(f);
        println!("mock {}", i + 1);
        io::stdout().flush().unwrap();
    }
    // Keep the final view alive until the consumer acknowledges it by closing stdin.
    let _ = input.next();
}
