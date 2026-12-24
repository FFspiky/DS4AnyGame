//! Single producer, local session only. No socket, files, paths, command channel or HID access.
//! The other end only opens this anonymous-page-backed section with FILE_MAP_READ.
use std::{
    ffi::c_void,
    ptr::NonNull,
    sync::atomic::{AtomicU32, Ordering},
};

pub const WORDS: usize = 64;
const SLOTS: usize = 16;
const COUNT: usize = 2 + WORDS * SLOTS;
pub const MAGIC: u32 = u32::from_le_bytes(*b"DER1");
pub type Frame = [u32; WORDS];
type Handle = *mut c_void;

#[link(name = "kernel32")]
unsafe extern "system" {
    fn CreateFileMappingW(
        file: Handle,
        attr: *const c_void,
        protect: u32,
        high: u32,
        low: u32,
        name: *const u16,
    ) -> Handle;
    fn MapViewOfFile(section: Handle, access: u32, hi: u32, lo: u32, bytes: usize) -> *mut c_void;
    fn UnmapViewOfFile(view: *const c_void) -> i32;
    fn CloseHandle(obj: Handle) -> i32;
    fn GetLastError() -> u32;
    fn GetTickCount64() -> u64;
}

pub fn tick() -> u32 {
    // Same monotonic Windows clock as the receiver. Wrap is intentional.
    unsafe { GetTickCount64() as u32 }
}

pub struct Channel {
    section: Handle,
    view: NonNull<[AtomicU32; COUNT]>,
    sequence: u32,
}

// SAFETY: A single writer owns the handle and view. No game object leaves a frame.
unsafe impl Send for Channel {}

impl Channel {
    pub fn open() -> Option<Self> {
        let name: Vec<u16> = format!("Local\\DS4AnyGame.ER.1.{}\0", std::process::id())
            .encode_utf16()
            .collect();
        let bytes = COUNT * 4;
        // SAFETY: NUL-terminated literal namespace, OS default process DACL, fresh
        // pagefile section only. Never reuse a section created by another process.
        unsafe {
            let section = CreateFileMappingW(
                -1isize as Handle,
                std::ptr::null(),
                4,
                0,
                bytes as u32,
                name.as_ptr(),
            );
            if section.is_null() {
                return None;
            }
            if GetLastError() == 183 {
                // ERROR_ALREADY_EXISTS
                CloseHandle(section);
                return None;
            }
            let Some(view) =
                NonNull::new(MapViewOfFile(section, 2, 0, 0, bytes).cast::<[AtomicU32; COUNT]>())
            else {
                CloseHandle(section);
                return None;
            };
            view.as_ref()[0].store(MAGIC, Ordering::Release);
            Some(Self {
                section,
                view,
                sequence: 0,
            })
        }
    }

    pub fn publish(&mut self, mut frame: Frame) {
        self.sequence = self.sequence.wrapping_add(1).max(1);
        let n = self.sequence;
        frame[1] = tick();
        frame[2] = std::process::id();
        // SAFETY: The complete aligned view is valid until drop. Invalidate both
        // ends before replacing a slot and publish the index last.
        let words = unsafe { self.view.as_ref() };
        let start = 2 + (n as usize % SLOTS) * WORDS;
        let slot = &words[start..start + WORDS];
        slot[0].swap(0, Ordering::SeqCst);
        slot[WORDS - 1].swap(0, Ordering::SeqCst);
        for i in 1..WORDS - 1 {
            slot[i].store(frame[i], Ordering::Relaxed);
        }
        slot[WORDS - 1].store(n, Ordering::Release);
        slot[0].store(n, Ordering::Release);
        words[1].store(n, Ordering::Release);
    }
}

impl Drop for Channel {
    fn drop(&mut self) {
        // SAFETY: This object exclusively owns the resources created above.
        unsafe {
            UnmapViewOfFile(self.view.as_ptr().cast());
            CloseHandle(self.section);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ring_is_bounded_and_refuses_a_second_writer() {
        let mut c = Channel::open().unwrap();
        assert!(Channel::open().is_none());
        for i in 1..=48 {
            let mut f = [0; WORDS];
            f[5] = i;
            c.publish(f);
        }
        let mem = unsafe { c.view.as_ref() };
        assert_eq!(mem[1].load(Ordering::Acquire), 48);
        for n in 33..=48 {
            let base = 2 + (n as usize % SLOTS) * WORDS;
            for off in [0, 5, 63] {
                assert_eq!(mem[base + off].load(Ordering::Relaxed), n);
            }
        }
    }
}
