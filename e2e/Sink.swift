import Cocoa
// Front window plus a listen-only tap; both log raw flags.
setbuf(stdout, nil)
let path = "/tmp/probe/sink.log"
let fh: FileHandle = { FileManager.default.createFile(atPath: path, contents: nil); return FileHandle(forWritingAtPath: path)! }()
func log(_ s: String) { fh.seekToEndOfFile(); fh.write((s + "\n").data(using: .utf8)!) }
let cb: CGEventTapCallBack = { _, type, e, _ in
    if type == .keyDown || type == .keyUp || type == .flagsChanged {
        log(String(format: "TAP t=%d kc=%d flags=0x%llx", type.rawValue, e.getIntegerValueField(.keyboardEventKeycode), e.flags.rawValue))
    }
    return Unmanaged.passUnretained(e)
}
final class D: NSObject, NSApplicationDelegate {
    var w: NSWindow!
    func applicationDidFinishLaunching(_ n: Notification) {
        w = NSWindow(contentRect: NSScreen.main!.frame, styleMask: [.titled], backing: .buffered, defer: false)
        let tv = NSTextView(frame: w.contentView!.bounds); w.contentView!.addSubview(tv)
        w.makeKeyAndOrderFront(nil); w.makeFirstResponder(tv); NSApp.activate(ignoringOtherApps: true)
        NSEvent.addLocalMonitorForEvents(matching: [.keyDown, .keyUp]) { e in
            log(String(format: "APP t=%d kc=%d flags=0x%llx", e.type.rawValue, e.keyCode, UInt64(e.cgEvent?.flags.rawValue ?? 0)))
            return nil
        }
        let mask: CGEventMask = (1 << 10) | (1 << 11) | (1 << 12)
        if let t = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .tailAppendEventTap, options: .listenOnly, eventsOfInterest: mask, callback: cb, userInfo: nil) {
            CFRunLoopAddSource(CFRunLoopGetMain(), CFMachPortCreateRunLoopSource(nil, t, 0), .commonModes)
            CGEvent.tapEnable(tap: t, enable: true); log("INFO tap ok")
        } else { log("INFO tap refused") }
    }
}
let app = NSApplication.shared; let d = D(); app.delegate = d; app.setActivationPolicy(.regular); app.run()
