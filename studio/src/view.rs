//! The game's picture and the free camera, through a block of memory shared with the mod on this computer (src/viewblock.h: the
//! offsets below are that file's; both sides are tested against tests/block.bin).

use std::sync::atomic::{fence, AtomicBool, Ordering};
use std::sync::Arc;

const MAGIC: u32 = 0x5658_4655;
const VERSION: u32 = 2;
const SLOTS: usize = 3;
const OBJECTS: usize = 384;
const PIXELS: usize = 65536;
const MAX_W: usize = 1600;
const MAX_H: usize = 1000;
const SLOT_BYTES: usize = MAX_W * MAX_H * 4;
pub const BYTES: usize = PIXELS + SLOT_BYTES * SLOTS;

const WIDTH: usize = 16;
const HEIGHT: usize = 20;
const LATEST: usize = 24;
const FRAMES: usize = 28;
const SLOT_SEQ: usize = 32;
const IN_GAME: usize = 44;
const SLOT_PROJ: usize = 48;
const OBJECT_SEQ: usize = 240;
const OBJECT_COUNT: usize = 244;
const STATE: usize = 248;
const FAILURES: usize = 252;
const MOVED: usize = 256;
const EDIT_ACK: usize = 260;
const ALIVE: usize = 264;
const BEAT: usize = 268;
const WANT_W: usize = 272;
const WANT_H: usize = 276;
const COMMAND: usize = 280;
const FLAGS: usize = 284;
const LOOK_X: usize = 288;
const LOOK_Y: usize = 292;
const KEYS: usize = 296;
const SPEED: usize = 300;
const EDIT_SEQ: usize = 304;
const EDIT_OP: usize = 308;
const EDIT_HANDLE: usize = 312;
const EDIT_AT: usize = 316;
const EDIT_RESULT: usize = 332;
const LIST: usize = 512;
const OBJECT_BYTES: usize = 128;

pub const FORWARD: u32 = 1;
pub const BACK: u32 = 2;
pub const LEFT: u32 = 4;
pub const RIGHT: u32 = 8;
pub const UP: u32 = 16;
pub const DOWN: u32 = 32;
pub const FAST: u32 = 64;
pub const SLOW: u32 = 128;

pub const FREE: u32 = 1;
pub const FROZEN: u32 = 2;
pub const NO_HUD: u32 = 4;
/// With FREE: the camera is only held still for a drag, so the game shows no signs of its photo mode and keeps its own look.
pub const QUIET: u32 = 8;

pub const MOVED_FLAG: u32 = 1;
pub const MOVABLE: u32 = 2;
const HAS_BOX: u32 = 4;
const HAS_CAPSULE: u32 = 8;
const HAS_SOLID: u32 = 16;

pub const PLACE: u32 = 1;
pub const RESTORE: u32 = 2;
pub const RESTORE_ALL: u32 = 3;
pub const DRAG: u32 = 4;

/// The game's answers to an edit.
pub const GONE: u32 = 1;
pub const FIXED: u32 = 2;
pub const DRIVEN: u32 = 3;
pub const FULL: u32 = 5;

/// One thing of the game's world. The shapes are the game's own numbers: nothing of them is made up here.
#[derive(Clone, Debug, PartialEq)]
pub struct Object {
    pub handle: u32,
    pub kind: u32,
    pub resident: i32,
    pub flags: u32,
    pub at: [f32; 3],
    pub yaw: f32,
    /// Centre and half extents of the box the game tests the object's visibility with.
    pub cull: Option<([f32; 3], [f32; 3])>,
    /// The character controller: centre, radius, height of the straight part.
    pub capsule: Option<([f32; 3], f32, f32)>,
    /// York's second controller, a box: centre and half extents.
    pub solid: Option<([f32; 3], [f32; 3])>,
    pub category: u32,
    pub subtype: u32,
    pub name: String,
}

impl Object {
    pub fn movable(&self) -> bool {
        self.flags & MOVABLE != 0
    }
    pub fn moved(&self) -> bool {
        self.flags & MOVED_FLAG != 0
    }
    /// The lines of the object's shapes, in the world: the collision of a character, the game's box of anything else.
    pub fn wire(&self) -> Vec<[[f32; 3]; 2]> {
        let mut lines = Vec::new();
        if let Some((centre, radius, height)) = self.capsule {
            capsule_wire(centre, radius, height, &mut lines);
        }
        if let Some((centre, half)) = self.solid {
            box_wire(centre, half, &mut lines);
        }
        if lines.is_empty() {
            if let Some((centre, half)) = self.cull {
                box_wire(centre, half, &mut lines);
            }
        }
        lines
    }
}

pub fn box_wire(c: [f32; 3], h: [f32; 3], out: &mut Vec<[[f32; 3]; 2]>) {
    let corner = |i: usize| [c[0] + if i & 1 != 0 { h[0] } else { -h[0] }, c[1] + if i & 2 != 0 { h[1] } else { -h[1] }, c[2] + if i & 4 != 0 { h[2] } else { -h[2] }];
    for i in 0..8 {
        for bit in [1, 2, 4] {
            if i & bit == 0 {
                out.push([corner(i), corner(i | bit)]);
            }
        }
    }
}

/// A flat ring around `c` with the radius `r`.
pub fn ring_wire(c: [f32; 3], r: f32, parts: usize, out: &mut Vec<[[f32; 3]; 2]>) {
    let at = |i: usize| {
        let a = i as f32 / parts as f32 * std::f32::consts::TAU;
        [c[0] + r * a.cos(), c[1], c[2] + r * a.sin()]
    };
    for i in 0..parts {
        out.push([at(i), at(i + 1)]);
    }
}

/// An upright capsule: `height` is its straight part, the round ends come on top of it.
pub fn capsule_wire(c: [f32; 3], r: f32, height: f32, out: &mut Vec<[[f32; 3]; 2]>) {
    let half = height * 0.5;
    for y in [c[1] - half, c[1] + half] {
        ring_wire([c[0], y, c[2]], r, 20, out);
    }
    for (dx, dz) in [(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)] {
        out.push([[c[0] + dx * r, c[1] - half, c[2] + dz * r], [c[0] + dx * r, c[1] + half, c[2] + dz * r]]);
    }
    // the round ends: half a circle over each of the two upright planes
    for (ax, az) in [(1.0, 0.0), (0.0, 1.0)] {
        for (side, y) in [(1.0, c[1] + half), (-1.0, c[1] - half)] {
            let at = |i: usize| {
                let a = i as f32 / 10.0 * std::f32::consts::PI;
                [c[0] + ax * r * a.cos(), y + side * r * a.sin(), c[2] + az * r * a.cos()]
            };
            for i in 0..10 {
                out.push([at(i), at(i + 1)]);
            }
        }
    }
}

pub struct Frame {
    pub width: usize,
    pub height: usize,
    pub rgba: Vec<u8>,
    pub proj: [f32; 16],
}

/// The mapped memory. Another program writes into it at any time, so everything is read piece by piece and checked.
struct Memory {
    base: *mut u8,
    len: usize,
    #[cfg(windows)]
    handle: *mut std::ffi::c_void,
    #[cfg(not(windows))]
    _own: Vec<u32>,
}
// SAFETY: plain memory, read and written through volatile accesses only.
unsafe impl Send for Memory {}
unsafe impl Sync for Memory {}

#[cfg(windows)]
mod win {
    use std::ffi::c_void;
    #[link(name = "kernel32")]
    extern "system" {
        pub fn OpenFileMappingW(access: u32, inherit: i32, name: *const u16) -> *mut c_void;
        pub fn MapViewOfFile(handle: *mut c_void, access: u32, high: u32, low: u32, bytes: usize) -> *mut c_void;
        pub fn UnmapViewOfFile(base: *const c_void) -> i32;
        pub fn CloseHandle(handle: *mut c_void) -> i32;
    }
    pub const READ_WRITE: u32 = 0x0002 | 0x0004;
}

impl Memory {
    #[cfg(windows)]
    fn open(id: u32) -> Option<Memory> {
        let name: Vec<u16> = format!("Local\\UltimateFIXDP.View.{id}").encode_utf16().chain([0]).collect();
        // SAFETY: a name ended by 0; the mapping fails as a whole when the block is smaller than what is asked for.
        unsafe {
            let handle = win::OpenFileMappingW(win::READ_WRITE, 0, name.as_ptr());
            if handle.is_null() {
                return None;
            }
            let base = win::MapViewOfFile(handle, win::READ_WRITE, 0, 0, BYTES) as *mut u8;
            if base.is_null() {
                win::CloseHandle(handle);
                return None;
            }
            Some(Memory { base, len: BYTES, handle })
        }
    }
    #[cfg(not(windows))]
    fn open(_id: u32) -> Option<Memory> {
        None
    }

    /// The bytes of a file in place of the game's memory: for the tests and for a look at the window without the game.
    #[cfg(not(windows))]
    fn of(bytes: &[u8]) -> Memory {
        let mut own = vec![0u32; BYTES / 4];
        for (word, b) in own.iter_mut().zip(bytes.chunks_exact(4)) {
            *word = u32::from_le_bytes([b[0], b[1], b[2], b[3]]);
        }
        Memory { base: own.as_mut_ptr() as *mut u8, len: BYTES, _own: own }
    }

    fn get(&self, at: usize) -> u32 {
        assert!(at % 4 == 0 && at + 4 <= self.len);
        // SAFETY: inside the block and aligned, checked above.
        unsafe { std::ptr::read_volatile(self.base.add(at) as *const u32) }
    }
    fn put(&self, at: usize, value: u32) {
        assert!(at % 4 == 0 && at + 4 <= PIXELS);
        // SAFETY: as in `get`.
        unsafe { std::ptr::write_volatile(self.base.add(at) as *mut u32, value) }
    }
    fn float(&self, at: usize) -> f32 {
        f32::from_bits(self.get(at))
    }
}

impl Drop for Memory {
    fn drop(&mut self) {
        #[cfg(windows)]
        // SAFETY: both came from `open` and nothing uses them any more.
        unsafe {
            win::UnmapViewOfFile(self.base as *const _);
            win::CloseHandle(self.handle);
        }
    }
}

pub struct View {
    memory: Arc<Memory>,
    stop: Arc<AtomicBool>,
    seen: u32,
    look: [i32; 2],
    rest: [f32; 2],
    sent: Option<u32>,
}

impl View {
    pub fn open(id: u32) -> Option<View> {
        View::with(Memory::open(id)?)
    }
    #[cfg(not(windows))]
    pub fn from_file(path: &std::path::Path) -> Option<View> {
        View::with(Memory::of(&std::fs::read(path).ok()?))
    }

    fn with(memory: Memory) -> Option<View> {
        if memory.get(0) != MAGIC || memory.get(4) != VERSION || memory.get(8) as usize != BYTES {
            return None;
        }
        let memory = Arc::new(memory);
        let stop = Arc::new(AtomicBool::new(false));
        // "The program is there": told by a thread of its own, so that a file dialog or a hidden window does not take the camera away
        let (its, ends) = (memory.clone(), stop.clone());
        std::thread::spawn(move || {
            while !ends.load(Ordering::Relaxed) {
                its.put(ALIVE, its.get(ALIVE).wrapping_add(1));
                std::thread::sleep(std::time::Duration::from_millis(200));
            }
        });
        let look = [memory.get(LOOK_X) as i32, memory.get(LOOK_Y) as i32];
        memory.put(KEYS, 0);
        memory.put(SPEED, 100);
        Some(View { memory, stop, seen: 0, look, rest: [0.0; 2], sent: None })
    }

    /// Asks for one more picture, no larger than this.
    pub fn ask(&self, width: u32, height: u32) {
        self.memory.put(WANT_W, width);
        self.memory.put(WANT_H, height);
        self.memory.put(BEAT, self.memory.get(BEAT).wrapping_add(1));
    }

    pub fn state(&self) -> u32 {
        self.memory.get(STATE)
    }
    pub fn in_game(&self) -> bool {
        self.memory.get(IN_GAME) != 0
    }
    pub fn failures(&self) -> u32 {
        self.memory.get(FAILURES)
    }

    pub fn set_flags(&self, flags: u32) {
        self.memory.put(FLAGS, flags);
        fence(Ordering::SeqCst);
        self.memory.put(COMMAND, self.memory.get(COMMAND).wrapping_add(1).max(1));
    }

    /// The switches as the Studio left them for the game, and how many times it changed them.
    #[cfg(test)]
    pub fn sent(&self) -> (u32, u32) {
        (self.memory.get(FLAGS), self.memory.get(COMMAND))
    }

    /// How many things stand where the Studio put them.
    pub fn moved(&self) -> u32 {
        self.memory.get(MOVED).min(OBJECTS as u32)
    }

    /// Asks the game to do something with an object: PLACE, DRAG, RESTORE, RESTORE_ALL. Only numbers go, and the game narrows
    /// each. False while the game has not taken the one before: the caller keeps its newest wish and asks again.
    pub fn edit(&mut self, op: u32, handle: u32, at: [f32; 3], yaw: f32) -> bool {
        let m = &self.memory;
        let seq = m.get(EDIT_SEQ);
        if m.get(EDIT_ACK) != seq {
            return false;
        }
        m.put(EDIT_OP, op);
        m.put(EDIT_HANDLE, handle);
        for (i, v) in at.iter().chain([&yaw]).enumerate() {
            m.put(EDIT_AT + i * 4, v.to_bits());
        }
        fence(Ordering::SeqCst);
        let next = seq.wrapping_add(1);
        m.put(EDIT_SEQ, next);
        self.sent = Some(next);
        true
    }

    /// The game's answer to the last edit, once: 0 done, GONE, FIXED, DRIVEN, FULL or another number for "refused".
    pub fn edited(&mut self) -> Option<u32> {
        let seq = self.sent?;
        if self.memory.get(EDIT_ACK) != seq {
            return None;
        }
        self.sent = None;
        Some(self.memory.get(EDIT_RESULT))
    }

    /// What the mouse did since the last time (points), the keys held, percent of the camera's own speed.
    pub fn steer(&mut self, look: [f32; 2], keys: u32, speed: u32) {
        for i in 0..2 {
            let whole = (self.rest[i] + look[i]).clamp(-10000.0, 10000.0);
            self.rest[i] = whole.fract();
            self.look[i] = self.look[i].wrapping_add(whole.trunc() as i32);
        }
        self.memory.put(SPEED, speed);
        self.memory.put(KEYS, keys);
        self.memory.put(LOOK_X, self.look[0] as u32);
        self.memory.put(LOOK_Y, self.look[1] as u32);
    }

    /// The newest picture, once.
    pub fn frame(&mut self) -> Option<Frame> {
        let m = &self.memory;
        let count = m.get(FRAMES);
        if count == 0 || count == self.seen {
            return None;
        }
        let slot = m.get(LATEST) as usize;
        let (width, height) = (m.get(WIDTH) as usize, m.get(HEIGHT) as usize);
        if slot >= SLOTS || width == 0 || height == 0 || width > MAX_W || height > MAX_H {
            return None;
        }
        let seq = m.get(SLOT_SEQ + slot * 4);
        fence(Ordering::SeqCst);
        if seq == 0 {
            return None;
        }
        let from = PIXELS + SLOT_BYTES * slot;
        let mut rgba = vec![255u8; width * height * 4];
        for (i, out) in rgba.chunks_exact_mut(4).enumerate() {
            // SAFETY: width * height * 4 is no more than a place holds (checked above), and the block was mapped in full.
            let p = unsafe { std::ptr::read_volatile((m.base.add(from) as *const u32).add(i)) };
            out[0] = (p >> 16) as u8;
            out[1] = (p >> 8) as u8;
            out[2] = p as u8;
        }
        let mut proj = [0.0; 16];
        for (i, v) in proj.iter_mut().enumerate() {
            *v = m.float(SLOT_PROJ + slot * 64 + i * 4);
        }
        fence(Ordering::SeqCst);
        if m.get(SLOT_SEQ + slot * 4) != seq || m.get(WIDTH) as usize != width || m.get(HEIGHT) as usize != height {
            return None; // written over meanwhile: the next one comes at once
        }
        self.seen = count;
        Some(Frame { width, height, rgba, proj })
    }

    /// What is near, or nothing when the list was just being written.
    pub fn objects(&self) -> Option<Vec<Object>> {
        let m = &self.memory;
        let seq = m.get(OBJECT_SEQ);
        fence(Ordering::SeqCst);
        if seq % 2 != 0 {
            return None;
        }
        let count = (m.get(OBJECT_COUNT) as usize).min(OBJECTS);
        let mut list = Vec::with_capacity(count);
        for n in 0..count {
            let o = LIST + n * OBJECT_BYTES;
            let three = |from: usize| [m.float(o + from), m.float(o + from + 4), m.float(o + from + 8)];
            let flags = m.get(o + 12);
            let at = three(16);
            let yaw = m.float(o + 28);
            if !at.iter().all(|v| v.is_finite() && v.abs() < 1e6) || !yaw.is_finite() {
                continue;
            }
            // a shape counts when its numbers are a place near the object and a size one can draw
            let fits = |c: [f32; 3], h: &[f32]| c.iter().zip(at).all(|(v, a)| (v - a).abs() < 5000.0) && h.iter().all(|v| *v > 0.01 && *v < 5000.0);
            let pair = |bit: u32, from: usize| Some((three(from), three(from + 12))).filter(|(c, h)| flags & bit != 0 && fits(*c, h));
            let capsule = Some((three(56), m.float(o + 68), m.float(o + 72))).filter(|(c, r, h)| flags & HAS_CAPSULE != 0 && fits(*c, &[*r]) && *h >= 0.0 && *h < 500.0);
            let words = m.get(o + 100);
            let name: Vec<u8> = (0..6).flat_map(|i| m.get(o + 104 + i * 4).to_le_bytes()).take_while(|&b| b != 0).filter(|b| (0x20..0x7F).contains(b)).collect();
            list.push(Object {
                handle: m.get(o),
                kind: m.get(o + 4) & 0xFF,
                resident: m.get(o + 8).min(49) as i32,
                flags,
                at,
                yaw,
                cull: pair(HAS_BOX, 32),
                capsule,
                solid: pair(HAS_SOLID, 76),
                category: words & 0xFFFF,
                subtype: words >> 16,
                name: String::from_utf8_lossy(&name).to_string(),
            });
        }
        fence(Ordering::SeqCst);
        (m.get(OBJECT_SEQ) == seq).then_some(list)
    }
}

impl Drop for View {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        self.memory.put(KEYS, 0);
    }
}

/// A point of the world in the picture: 0..1 from the left and the top, and how deep it lies. Nothing behind the camera.
pub fn project(m: &[f32; 16], p: [f32; 3]) -> Option<([f32; 2], f32)> {
    let c = |j: usize| p[0] * m[j] + p[1] * m[4 + j] + p[2] * m[8 + j] + m[12 + j];
    let w = c(3);
    if !(w > 0.5) {
        return None;
    }
    Some(([c(0) / w * 0.5 + 0.5, 0.5 - c(1) / w * 0.5], w))
}

/// A line of the world as it lies in the picture (0..1 from the left and the top); the part behind the camera is cut off.
pub fn segment(m: &[f32; 16], a: [f32; 3], b: [f32; 3]) -> Option<[[f32; 2]; 2]> {
    let clip = |p: [f32; 3]| {
        let c = |j: usize| p[0] * m[j] + p[1] * m[4 + j] + p[2] * m[8 + j] + m[12 + j];
        [c(0), c(1), c(3)]
    };
    const NEAR: f32 = 0.5;
    let (mut a, mut b) = (clip(a), clip(b));
    if !(a[2] > NEAR) && !(b[2] > NEAR) {
        return None;
    }
    if !(a[2] > NEAR) {
        std::mem::swap(&mut a, &mut b);
    }
    if !(b[2] > NEAR) {
        let t = (a[2] - NEAR) / (a[2] - b[2]);
        b = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, NEAR];
    }
    let flat = |p: [f32; 3]| [p[0] / p[2] * 0.5 + 0.5, 0.5 - p[1] / p[2] * 0.5];
    let (a, b) = (flat(a), flat(b));
    (a.iter().chain(&b).all(|v| v.is_finite())).then_some([a, b])
}

/// Where the line of sight through a point of the picture meets the level `y`: the place on the floor. Nothing when it looks up or
/// the place is farther than 3000 units from `near`.
pub fn on_level(m: &[f32; 16], at: [f32; 2], y: f32, near: [f32; 3]) -> Option<[f32; 3]> {
    // x' = (P·m)_0 / (P·m)_3 and the same for y': two equations with the two unknowns X and Z
    let (sx, sy) = ((at[0] * 2.0 - 1.0) as f64, (1.0 - at[1] * 2.0) as f64);
    let e = |i: usize| m[i] as f64;
    let y = y as f64;
    let row = |j: usize, s: f64| (e(j) - s * e(3), e(8 + j) - s * e(11), -(y * (e(4 + j) - s * e(7)) + e(12 + j) - s * e(15)));
    let ((a, b, c), (d, f, g)) = (row(0, sx), row(1, sy));
    let det = a * f - b * d;
    if !det.is_finite() || det.abs() < 1e-9 {
        return None;
    }
    let p = [((c * f - b * g) / det) as f32, y as f32, ((a * g - c * d) / det) as f32];
    let (_, _) = project(m, p)?; // in front of the camera
    let far = (p[0] - near[0]).hypot(p[2] - near[2]);
    (far < 3000.0).then_some(p)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> View {
        View::from_file(&std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/block.bin")).unwrap()
    }

    #[test]
    fn reads_what_the_mod_writes() {
        let mut v = sample();
        assert!(v.in_game());
        assert_eq!((v.state(), v.failures()), (FREE | NO_HUD, 3));
        let list = v.objects().unwrap();
        assert_eq!(list.len(), 3);
        let emily = &list[0];
        assert_eq!((emily.handle, emily.kind, emily.resident, emily.name.as_str()), (0x30004, 2, 6, "Emily"));
        assert_eq!((emily.at, emily.yaw, emily.subtype), ([10.5, 1.0, -20.0], 0.5, 0x7F06));
        assert!(emily.movable() && !emily.moved() && emily.cull.is_some() && emily.solid.is_none());
        assert_eq!(emily.capsule, Some(([10.5, 8.4, -20.0], 4.0, 4.0)));
        let york = &list[1];
        assert_eq!((york.handle, york.kind, york.name.as_str()), (0x10001, 1, "York"));
        assert_eq!(york.solid, Some(([12.0, 10.4, -22.0], [3.2, 2.0, 3.2])));
        assert!(york.cull.is_none() && york.capsule.is_some());
        let car = &list[2];
        assert_eq!((car.handle, car.kind, car.subtype, car.name.as_str()), (0x20147, 0x53, 7, ""));
        assert!(car.moved() && car.movable() && car.capsule.is_none());
        assert_eq!(car.cull, Some(([30.0, 6.0, -40.0], [12.0, 6.0, 26.0])));
        assert_eq!(v.moved(), 1);
        // blue first in the game's memory
        unsafe { std::ptr::write_volatile(v.memory.base.add(PIXELS + SLOT_BYTES) as *mut u32, 0x0011_2233) };
        let f = v.frame().unwrap();
        assert_eq!((f.width, f.height, f.proj[0], f.proj[15]), (320, 180, 100.0, 115.0));
        assert_eq!(&f.rgba[..4], &[0x11, 0x22, 0x33, 255]);
        assert!(v.frame().is_none()); // the same one is not given twice
    }

    #[test]
    fn writes_what_the_mod_reads() {
        let mut v = sample();
        assert_eq!((v.memory.get(BEAT), v.memory.get(WANT_W), v.memory.get(COMMAND)), (12, 1280, 13));
        v.ask(800, 600);
        v.set_flags(FREE | FROZEN);
        v.steer([10.6, -3.2], FORWARD | FAST, 200);
        v.steer([0.6, 0.0], 0, 200);
        assert_eq!((v.memory.get(BEAT), v.memory.get(WANT_W), v.memory.get(WANT_H)), (13, 800, 600));
        assert_eq!((v.memory.get(COMMAND), v.memory.get(FLAGS)), (14, 3));
        assert_eq!((v.memory.get(LOOK_X) as i32, v.memory.get(LOOK_Y) as i32), (-14 + 11, 15 - 3));
        assert_eq!((v.memory.get(KEYS), v.memory.get(SPEED)), (0, 200));
    }

    #[test]
    fn an_edit_waits_for_the_one_before() {
        let mut v = sample();
        assert_eq!((v.memory.get(EDIT_SEQ), v.memory.get(EDIT_ACK), v.memory.get(EDIT_OP), v.memory.get(EDIT_HANDLE)), (22, 21, PLACE, 0x30004));
        assert_eq!((v.memory.float(EDIT_AT), v.memory.float(EDIT_AT + 12), v.memory.get(EDIT_RESULT)), (1.0, 0.25, DRIVEN));
        assert!(!v.edit(DRAG, 0x20147, [5.0, 6.0, 7.0], 1.5)); // the game has not taken number 22 yet
        assert_eq!((v.memory.get(EDIT_SEQ), v.memory.get(EDIT_HANDLE)), (22, 0x30004));
        assert!(v.edited().is_none());
        unsafe { std::ptr::write_volatile(v.memory.base.add(EDIT_ACK) as *mut u32, 22) };
        assert!(v.edit(DRAG, 0x20147, [5.0, 6.0, 7.0], 1.5));
        assert_eq!((v.memory.get(EDIT_SEQ), v.memory.get(EDIT_OP), v.memory.get(EDIT_HANDLE)), (23, DRAG, 0x20147));
        assert_eq!((v.memory.float(EDIT_AT + 4), v.memory.float(EDIT_AT + 12)), (6.0, 1.5));
        assert!(v.edited().is_none());
        unsafe { std::ptr::write_volatile(v.memory.base.add(EDIT_ACK) as *mut u32, 23) };
        assert_eq!(v.edited(), Some(DRIVEN));
        assert!(v.edited().is_none()); // once
    }

    #[test]
    fn shapes_become_lines_and_a_line_is_cut_at_the_camera() {
        let (mut lines, m) = (Vec::new(), look_at([0.0, 10.0, 100.0], [0.0, 10.0, 0.0]));
        box_wire([0.0, 10.0, 0.0], [5.0, 5.0, 5.0], &mut lines);
        assert_eq!(lines.len(), 12);
        assert!(lines.iter().all(|l| (0..3).filter(|&i| l[0][i] != l[1][i]).count() == 1));
        lines.clear();
        capsule_wire([0.0, 10.0, 0.0], 4.0, 4.0, &mut lines);
        let (low, high) = lines.iter().flatten().fold((f32::MAX, f32::MIN), |(l, h), p| (l.min(p[1]), h.max(p[1])));
        assert!((low - 4.0).abs() < 0.01 && (high - 16.0).abs() < 0.01, "{low} {high}"); // 10 -+ (2 + 4)
        // in front: both ends; across the camera's plane: cut, still inside the numbers; behind: nothing
        let whole = segment(&m, [-5.0, 10.0, 0.0], [5.0, 10.0, 0.0]).unwrap();
        assert!((whole[0][1] - 0.5).abs() < 0.01 && whole[0][0] < 0.5 && whole[1][0] > 0.5);
        let cut = segment(&m, [3.0, 10.0, 50.0], [3.0, 10.0, 200.0]).unwrap();
        assert!(cut.iter().flatten().all(|v| v.is_finite()) && cut[1][0] > cut[0][0]);
        assert!(segment(&m, [3.0, 10.0, 150.0], [3.0, 10.0, 200.0]).is_none());
    }

    #[test]
    fn refuses_a_broken_block() {
        let v = sample();
        let mut broken = sample();
        broken.memory.put(WIDTH, 100000);
        assert!(broken.frame().is_none());
        broken.memory.put(WIDTH, 320);
        broken.memory.put(LATEST, 3);
        assert!(broken.frame().is_none());
        v.memory.put(OBJECT_COUNT, u32::MAX);
        assert_eq!(v.objects().unwrap().len(), OBJECTS);
        v.memory.put(OBJECT_SEQ, 9);
        assert!(v.objects().is_none());
        v.memory.put(OBJECT_SEQ, 8);
        v.memory.put(OBJECT_COUNT, 3);
        v.memory.put(LIST + 56 + 12, f32::NAN.to_bits()); // a capsule that is no size: the object stays, the shape goes
        v.memory.put(LIST + 128 + 16, f32::INFINITY.to_bits()); // a place that is no place: the object goes
        let list = v.objects().unwrap();
        assert_eq!(list.len(), 2);
        assert!(list[0].capsule.is_none() && list[0].cull.is_some() && list[1].kind == 0x53);
        let mut bytes = std::fs::read(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/block.bin")).unwrap();
        bytes[4] = 1;
        assert!(View::with(Memory::of(&bytes)).is_none());
    }

    #[test]
    fn a_point_of_the_floor_is_found_again() {
        let m = look_at([100.0, 40.0, -300.0], [130.0, 10.0, -200.0]);
        for p in [[130.0, 5.0, -200.0], [90.0, 5.0, -150.0], [160.0, 5.0, -120.0]] {
            let (at, _) = project(&m, p).unwrap();
            let back = on_level(&m, at, 5.0, [100.0, 5.0, -300.0]).unwrap();
            assert!((back[0] - p[0]).abs() < 0.1 && (back[2] - p[2]).abs() < 0.1, "{back:?} {p:?}");
        }
        assert!(on_level(&m, [0.5, -3.0], 5.0, [100.0, 5.0, -300.0]).is_none()); // the sky
        assert!(project(&m, [70.0, 40.0, -400.0]).is_none()); // behind
    }
}

/// A camera's matrix as the game makes it (right-handed, row vectors), for the tests.
#[cfg(test)]
pub fn look_at(eye: [f32; 3], to: [f32; 3]) -> [f32; 16] {
    let sub = |a: [f32; 3], b: [f32; 3]| [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    let dot = |a: [f32; 3], b: [f32; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let cross = |a: [f32; 3], b: [f32; 3]| [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    let unit = |a: [f32; 3]| {
        let l = dot(a, a).sqrt();
        [a[0] / l, a[1] / l, a[2] / l]
    };
    let z = unit(sub(eye, to));
    let x = unit(cross([0.0, 1.0, 0.0], z));
    let y = cross(z, x);
    let view = [x[0], y[0], z[0], 0.0, x[1], y[1], z[1], 0.0, x[2], y[2], z[2], 0.0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1.0];
    let (ys, near, far) = (1.0 / (0.35f32).tan(), 1.0, 20000.0);
    let proj = [ys * 9.0 / 16.0, 0.0, 0.0, 0.0, 0.0, ys, 0.0, 0.0, 0.0, 0.0, far / (near - far), -1.0, 0.0, 0.0, near * far / (near - far), 0.0];
    let mut m = [0.0; 16];
    for r in 0..4 {
        for c in 0..4 {
            m[r * 4 + c] = (0..4).map(|k| view[r * 4 + k] * proj[k * 4 + c]).sum();
        }
    }
    m
}
