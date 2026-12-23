// Drives the real rdev VirtualInput the way RustDesk's Map mode does, next to a copy of the
// Enigo / fix_modifiers calls from input_service.rs. The sink logs what an app receives.
use rdev::{CGEventSourceStateID, CGEventTapLocation, EventType, Key, RawKey, VirtualInput};
use std::{ffi::c_void, io::Write, thread::sleep, time::Duration};

#[repr(C)]
#[derive(Clone, Copy)]
struct Pt { x: f64, y: f64 }

#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn CGEventSourceCreate(state: i32) -> *mut c_void;
    fn CGEventCreateMouseEvent(src: *mut c_void, ty: u32, p: Pt, button: u32) -> *mut c_void;
    fn CGEventCreateKeyboardEvent(src: *mut c_void, code: u16, down: bool) -> *mut c_void;
    fn CGEventSetFlags(e: *mut c_void, flags: u64);
    fn CGEventPost(tap: u32, e: *mut c_void);
    fn CGEventSourceKeyState(state: i32, code: u16) -> bool;
    fn CGEventSourceFlagsState(state: i32) -> u64;
}
#[link(name = "CoreFoundation", kind = "framework")]
extern "C" { fn CFRelease(p: *mut c_void); }

const HID: u32 = 0;
const MOVED: u32 = 5;
const LDOWN: u32 = 1;
const LUP: u32 = 2;
const CMD: u16 = 0x37;
const SHIFT: u16 = 0x38;
const C: u16 = 8;
const PAIRS: [(u16, u16); 4] = [(0x38, 0x3c), (0x3a, 0x3d), (0x3b, 0x3e), (0x37, 0x36)];

fn ms(n: u64) { sleep(Duration::from_millis(n)) }

fn mark(s: &str) {
    ms(60);
    let mut f = std::fs::OpenOptions::new().create(true).append(true).open("/tmp/probe/sink.log").unwrap();
    writeln!(f, "MARK {s}").unwrap();
}

struct Host { vi: VirtualInput, src: *mut c_void, x: f64, y: f64 }

impl Host {
    fn vi() -> VirtualInput {
        VirtualInput::new(CGEventSourceStateID::CombinedSessionState, CGEventTapLocation::Session).unwrap()
    }
    #[cfg(feature = "carry")]
    fn reset(&mut self) {
        let held = self.vi.held_modifiers();
        self.vi = Self::vi();
        self.vi.set_held_modifiers(held);
    }
    #[cfg(not(feature = "carry"))]
    fn reset(&mut self) {
        self.vi = Self::vi();
    }
    fn new() -> Self {
        Self { vi: Self::vi(), src: unsafe { CGEventSourceCreate(0) }, x: 500., y: 400. }
    }
    fn key(&self, code: u16, down: bool) {
        let k = Key::RawKey(RawKey::MacVirtualKeycode(code as _));
        self.vi.simulate(&if down { EventType::KeyPress(k) } else { EventType::KeyRelease(k) }).unwrap();
        ms(12); // key_sleep()
    }
    fn tap(&self, code: u16) { self.key(code, true); ms(30); self.key(code, false); }
    // Enigo in Map mode: ignore_flags is on, so the event keeps the flags it was created with.
    fn mouse(&mut self, ty: u32, flags: Option<u64>) {
        unsafe {
            let e = CGEventCreateMouseEvent(self.src, ty, Pt { x: self.x, y: self.y }, 0);
            if let Some(f) = flags { CGEventSetFlags(e, f); }
            CGEventPost(HID, e);
            CFRelease(e);
        }
    }
    fn mv(&mut self) {
        self.x = if self.x > 600. { 500. } else { self.x + 3. };
        self.mouse(MOVED, None);
    }
    // fix_modifiers(&[], en, 0): get_key_state reads the HID state, key_up posts at the HID tap.
    fn fix_modifiers(&self) -> u32 {
        let mut n = 0;
        for (l, r) in PAIRS {
            for k in [l, r] {
                unsafe {
                    if CGEventSourceKeyState(1, l) || CGEventSourceKeyState(1, r) {
                        let e = CGEventCreateKeyboardEvent(self.src, k, false);
                        CGEventPost(HID, e);
                        CFRelease(e);
                        n += 1;
                    }
                }
            }
        }
        n
    }
    fn click(&mut self) -> u32 {
        let n = self.fix_modifiers();
        self.mouse(LDOWN, None);
        ms(60);
        self.mouse(LUP, None);
        n
    }
    fn state(&self) -> String {
        unsafe { format!("hidkey={} comb={:#x} hid={:#x}", CGEventSourceKeyState(1, CMD), CGEventSourceFlagsState(0), CGEventSourceFlagsState(1)) }
    }
    // Back to a clean state between runs, whatever the previous run left behind.
    fn clean(&mut self) {
        for (l, r) in PAIRS { for k in [l, r] { self.key(k, true); self.key(k, false); } }
        self.fix_modifiers();
        ms(60);
        self.mouse(MOVED, Some(0x100));
        ms(250);
    }
}

fn main() {
    let mut h = Host::new();
    h.mv(); ms(200); h.click(); ms(500);
    let n = 10;
    for i in 0..n {
        for (name, m) in [("SHIFT", SHIFT), ("CMD", CMD)] {
            // The report in rdev#28: key typed after the modifier's key-up.
            h.clean(); mark(&format!("STALE-{name} {i} want=none"));
            h.key(m, true); ms(60);
            for _ in 0..4 { h.mv(); ms(8); }
            h.key(m, false); h.tap(C); ms(80); h.tap(C);
        }
        // Control: the modifier is held.
        h.clean(); mark(&format!("HELD {i} want=cmd"));
        h.key(CMD, true); ms(60); h.tap(C); h.key(CMD, false);
        // he-sirui's script: a mouse move without the Cmd flag while Cmd is held.
        h.clean(); mark(&format!("HELD-FOREIGN-MOVE {i} want=cmd"));
        h.key(CMD, true); ms(60); h.mouse(MOVED, Some(0x100)); ms(60); h.tap(C); h.key(CMD, false);
        // RustDesk's own pointer moves around the Cmd press.
        for d in [0u64, 5] {
            h.clean(); mark(&format!("HELD-OWN-MOVE-{d}ms {i} want=cmd"));
            let k = Key::RawKey(RawKey::MacVirtualKeycode(CMD as _));
            h.mv(); h.vi.simulate(&EventType::KeyPress(k)).unwrap(); ms(d);
            for _ in 0..6 { h.mv(); ms(4); }
            h.tap(C); h.key(CMD, false);
        }
        // The controller's key-up never arrives. Then the user moves and clicks, then types.
        for moves in [true, false] {
            h.clean(); mark(&format!("LOSTUP-NOCLICK moves={moves} {i} want=stuck"));
            h.key(CMD, true); ms(60);
            if moves { for _ in 0..5 { h.mv(); ms(8); } }
            ms(400); h.tap(C);
            h.clean(); mark(&format!("LOSTUP-CLICK moves={moves} {i} want=none"));
            h.key(CMD, true); ms(60);
            if moves { for _ in 0..5 { h.mv(); ms(8); } }
            ms(400);
            if moves { h.mv(); ms(30); }
            let s = h.state(); let f = h.click();
            mark(&format!("  note before click {s} fixed={f}"));
            ms(200); h.tap(C); ms(80); h.tap(C);
        }
        // Another connection resets the input state while Cmd is held.
        h.clean(); mark(&format!("RESET-WHILE-HELD {i} want=cmd"));
        h.key(CMD, true); ms(60); h.reset(); ms(20); h.tap(C); h.key(CMD, false);
        h.clean(); mark(&format!("RESET-WHILE-SHIFT-HELD {i} want=shift"));
        h.key(SHIFT, true); ms(60); h.reset(); ms(20); h.tap(C); h.key(SHIFT, false);
        // The modifier is released through the new input, then a key.
        h.clean(); mark(&format!("RESET-THEN-RELEASE {i} want=none"));
        h.key(CMD, true); ms(60); h.reset(); ms(20); h.key(CMD, false); h.tap(C);
        h.clean(); mark(&format!("RESET-NOTHING-HELD {i} want=none"));
        h.reset(); ms(20); h.tap(C);
    }
    // Flags of ordinary keys, alone and with one modifier: base and PR must agree.
    let keys: Vec<u16> = vec![0, 1, 8, 18, 24, 27, 36, 48, 49, 51, 65, 67, 69, 71, 75, 76, 78, 82, 83, 91, 92,
        96, 97, 98, 100, 101, 109, 111, 105, 107, 113, 114, 115, 116, 117, 119, 121, 123, 124, 125, 126, 10, 93, 94];
    for (mname, m) in [("none", None), ("shift", Some(SHIFT)), ("rshift", Some(0x3c)), ("option", Some(0x3a)), ("roption", Some(0x3d)), ("fn", Some(0x3f))] {
        for k in &keys {
            if mname == "fn" && ![0u16, 8, 115, 123].contains(k) { continue; }
            h.clean(); mark(&format!("SWEEP {mname} {k}"));
            if let Some(m) = m { h.key(m, true); ms(20); }
            h.tap(*k);
            if let Some(m) = m { h.key(m, false); }
        }
    }
    h.clean(); mark("END");
}
