//! Steam 1245620. An optional native observer for an already authorised,
//! offline mod host. No DllMain activation, remote process access, loader,
//! code patches, controller output, save writes, or input emulation.
mod channel;
mod observe;

use channel::Channel;
use eldenring::cs::{CSTaskGroupIndex, CSTaskImp};
use fromsoftware_shared::{GameVersion, LANG_ID_EN, RecurringTask, SharedTaskImpExt};
use pelite::pe64::PeView;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetModuleHandleW(name: *const u16) -> *const u8;
}

struct BaseGame;
impl GameVersion for BaseGame {
    const NAME: &'static str = "elden ring";
    fn from_lang_version(lang: u16, version: &str) -> Option<Self> {
        (lang == LANG_ID_EN && version == "2.7.2.0").then_some(Self)
    }
}

fn compatible() -> bool {
    let Ok(exe) = std::env::current_exe() else {
        return false;
    };
    if !exe
        .file_name()
        .is_some_and(|s| s.eq_ignore_ascii_case("eldenring.exe"))
        || std::env::var("SteamAppId").as_deref() != Ok("1245620")
    {
        return false;
    }
    // SAFETY: null asks Windows for this process's already-loaded main image.
    // This checks the product and version before using any versioned API.
    let module = unsafe { GetModuleHandleW(std::ptr::null()) };
    !module.is_null() && BaseGame::detect(&unsafe { PeView::module(module) }).is_ok()
}

static STARTED: AtomicBool = AtomicBool::new(false);

/// Only an explicit invocation of this symbol by the user's offline host
/// starts the observer. The host must keep the library loaded until exit.
#[unsafe(no_mangle)]
pub extern "C" fn ds4ag_elden_start() -> bool {
    catch_unwind(|| {
        if !compatible() || STARTED.swap(true, Ordering::AcqRel) {
            return false;
        }
        let started = std::thread::Builder::new()
            .name("DS4AG ER observation".into())
            .spawn(|| {
                let _ = catch_unwind(register);
            })
            .is_ok();
        if !started {
            STARTED.store(false, Ordering::Release);
        }
        started
    })
    .unwrap_or(false)
}

fn register() {
    let Ok(runtime) = CSTaskImp::wait_for_instance(Duration::from_secs(30)) else {
        return;
    };
    let Some(mut channel) = Channel::open() else {
        return;
    };
    let mut observer = observe::Observer::default();
    let mut failed = false;
    let task = RecurringTask::new(move |_| {
        if failed {
            return;
        }
        let outcome = catch_unwind(AssertUnwindSafe(|| observer.frame()));
        let frame = match outcome {
            Ok(f) => f,
            Err(_) => {
                failed = true;
                observe::inactive(4)
            }
        };
        channel.publish(frame);
    });
    let handle = runtime.run_recurring(task, CSTaskGroupIndex::FrameEnd);
    // This is a process-lifetime plugin. Dropping the registration handle
    // immediately would cancel the task before it receives a single frame.
    std::mem::forget(handle);
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refuse_other_hosts_before_initialising_the_sdk() {
        assert!(!ds4ag_elden_start());
        assert!(!STARTED.load(Ordering::Relaxed));
        assert!(BaseGame::from_lang_version(LANG_ID_EN, "2.7.2.0").is_some());
        for v in ["2.7.2.1", "2.6.2.0", "2.7.3.0", "1.17.2", ""] {
            assert!(BaseGame::from_lang_version(LANG_ID_EN, v).is_none());
        }
    }
}
