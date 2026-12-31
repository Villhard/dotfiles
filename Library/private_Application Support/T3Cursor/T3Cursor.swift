import AppKit
import Carbon.HIToolbox
import CoreGraphics
import Darwin
import Foundation

private let targetBundleID = "com.t3tools.t3code"
private let cgsFrameworkPath = "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
private let keyDownEventMask: CGEventMask = CGEventMask(1) << CGEventMask(CGEventType.keyDown.rawValue)

private func writeStderr(_ message: String) {
    FileHandle.standardError.write(Data((message + "\n").utf8))
}

private func failFast(_ message: String) -> Never {
    writeStderr(message)
    exit(EXIT_FAILURE)
}

// MARK: - Private CoreGraphics connection API

private enum CGSPrivateAPIError: LocalizedError {
    case frameworkUnavailable(String)
    case missingSymbols([String])
    case noConnection
    case propertyRejected(Int32)

    var errorDescription: String? {
        switch self {
        case .frameworkUnavailable(let reason):
            return "не удалось загрузить CoreGraphics: \(reason)"
        case .missingSymbols(let names):
            return "в CoreGraphics нет символов: \(names.joined(separator: ", "))"
        case .noConnection:
            return "CGSMainConnectionID вернул 0"
        case .propertyRejected(let status):
            return "CGSSetConnectionProperty(SetsCursorInBackground) вернул CGError \(status)"
        }
    }
}

private struct CGSPrivateAPI {
    typealias MainConnectionIDFunction = @convention(c) () -> UInt32
    // CGError is an Int32; CFString/CFTypeRef are passed as pointers.
    typealias SetConnectionPropertyFunction = @convention(c) (UInt32, UInt32, CFString, CFTypeRef) -> Int32

    private let mainConnectionIDFunction: MainConnectionIDFunction
    private let setConnectionPropertyFunction: SetConnectionPropertyFunction

    static func load() throws -> CGSPrivateAPI {
        guard let handle = dlopen(cgsFrameworkPath, RTLD_LAZY | RTLD_LOCAL) else {
            let reason = dlerror().map { String(cString: $0) } ?? "dlopen вернул nil без dlerror"
            throw CGSPrivateAPIError.frameworkUnavailable(reason)
        }

        var missing: [String] = []
        let mainSymbol = dlsym(handle, "CGSMainConnectionID")
        let setPropertySymbol = dlsym(handle, "CGSSetConnectionProperty")
        if mainSymbol == nil {
            missing.append("CGSMainConnectionID")
        }
        if setPropertySymbol == nil {
            missing.append("CGSSetConnectionProperty")
        }
        guard missing.isEmpty, let mainSymbol, let setPropertySymbol else {
            throw CGSPrivateAPIError.missingSymbols(missing)
        }

        // The framework handle is intentionally kept open for the process lifetime,
        // because the function pointers must stay valid.
        return CGSPrivateAPI(
            mainConnectionIDFunction: unsafeBitCast(mainSymbol, to: MainConnectionIDFunction.self),
            setConnectionPropertyFunction: unsafeBitCast(setPropertySymbol, to: SetConnectionPropertyFunction.self)
        )
    }

    func mainConnectionID() throws -> UInt32 {
        let connectionID = mainConnectionIDFunction()
        guard connectionID != 0 else {
            throw CGSPrivateAPIError.noConnection
        }
        return connectionID
    }

    func setCursorInBackground(connectionID: UInt32) throws {
        let status = setConnectionPropertyFunction(
            connectionID,
            connectionID,
            "SetsCursorInBackground" as CFString,
            kCFBooleanTrue
        )
        guard CGError(rawValue: status) == .success else {
            throw CGSPrivateAPIError.propertyRejected(status)
        }
    }
}

// MARK: - Event tap

private func makeEventTap(userInfo: UnsafeMutableRawPointer?) -> CFMachPort? {
    CGEvent.tapCreate(
        tap: .cgSessionEventTap,
        place: .headInsertEventTap,
        options: .listenOnly,
        eventsOfInterest: keyDownEventMask,
        callback: t3CursorEventTapCallback,
        userInfo: userInfo
    )
}

private func probeEventTap() -> Bool {
    guard let tap = makeEventTap(userInfo: nil) else {
        return false
    }
    let enabled = CGEvent.tapIsEnabled(tap: tap)
    CGEvent.tapEnable(tap: tap, enable: false)
    CFMachPortInvalidate(tap)
    return enabled
}

// Runs on the main run loop because the tap source is attached to CFRunLoopGetMain().
private func t3CursorEventTapCallback(
    proxy: CGEventTapProxy,
    type: CGEventType,
    event: CGEvent,
    userInfo: UnsafeMutableRawPointer?
) -> Unmanaged<CGEvent>? {
    if let userInfo {
        let hider = Unmanaged<CursorHider>.fromOpaque(userInfo).takeUnretainedValue()
        hider.handle(eventType: type, event: event)
    }
    return Unmanaged.passUnretained(event)
}

private enum CursorHiderError: LocalizedError {
    case eventTapCreationFailed
    case runLoopSourceCreationFailed
    case eventTapNotEnabled

    var errorDescription: String? {
        switch self {
        case .eventTapCreationFailed:
            return "CGEvent.tapCreate вернул nil; проверьте Input Monitoring для T3Cursor.app"
        case .runLoopSourceCreationFailed:
            return "CFMachPortCreateRunLoopSource вернул nil"
        case .eventTapNotEnabled:
            return "CGEventTap создан, но остался выключенным"
        }
    }
}

private final class CursorHider {
    // Keys that edit text but do not carry a printable Unicode scalar in every case.
    private static let acceptedEditingKeyCodes: Set<Int> = [
        kVK_Return,
        kVK_ANSI_KeypadEnter,
        kVK_Space,
        kVK_Delete,
        kVK_ForwardDelete
    ]

    // Keys that never insert printable text: navigation, function keys, modifiers,
    // media keys and input-method switches.
    private static let ignoredKeyCodes: Set<Int> = [
        kVK_Tab,
        kVK_Escape,
        kVK_Command,
        kVK_RightCommand,
        kVK_Shift,
        kVK_RightShift,
        kVK_Option,
        kVK_RightOption,
        kVK_Control,
        kVK_RightControl,
        kVK_CapsLock,
        kVK_Function,

        kVK_F1, kVK_F2, kVK_F3, kVK_F4, kVK_F5, kVK_F6, kVK_F7, kVK_F8, kVK_F9, kVK_F10,
        kVK_F11, kVK_F12, kVK_F13, kVK_F14, kVK_F15, kVK_F16, kVK_F17, kVK_F18, kVK_F19, kVK_F20,

        kVK_LeftArrow,
        kVK_RightArrow,
        kVK_UpArrow,
        kVK_DownArrow,
        kVK_Home,
        kVK_End,
        kVK_PageUp,
        kVK_PageDown,
        kVK_Help,
        kVK_ContextualMenu,
        kVK_ANSI_KeypadClear,
        kVK_VolumeUp,
        kVK_VolumeDown,
        kVK_Mute,
        kVK_JIS_Eisu,
        kVK_JIS_Kana,
        0x7F // kVK_Power, not exposed by the current HIToolbox header.
    ]

    private var eventTap: CFMachPort?
    private var runLoopSource: CFRunLoopSource?
    private var observerTokens: [NSObjectProtocol] = []
    private var signalSources: [DispatchSourceSignal] = []
    private var didCleanUp = false

    func start() throws {
        guard let tap = makeEventTap(userInfo: Unmanaged.passUnretained(self).toOpaque()) else {
            throw CursorHiderError.eventTapCreationFailed
        }
        guard let source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, tap, 0) else {
            CFMachPortInvalidate(tap)
            throw CursorHiderError.runLoopSourceCreationFailed
        }

        eventTap = tap
        runLoopSource = source
        CFRunLoopAddSource(CFRunLoopGetMain(), source, CFRunLoopMode.commonModes)
        CGEvent.tapEnable(tap: tap, enable: true)
        guard CGEvent.tapIsEnabled(tap: tap) else {
            cleanUp()
            throw CursorHiderError.eventTapNotEnabled
        }

        installSignalHandlers()
        installWorkspaceObservers()

        writeStderr("[T3Cursor] event tap active: cgSessionEventTap, listenOnly, keyDown; target=\(targetBundleID)")
    }

    func run() -> Never {
        withExtendedLifetime(self) {
            CFRunLoopRun()
        }
        cleanUp()
        failFast("[T3Cursor] main run loop stopped unexpectedly")
    }

    func handle(eventType: CGEventType, event: CGEvent) {
        switch eventType {
        case .tapDisabledByTimeout, .tapDisabledByUserInput:
            handleTapDisabled(eventType)
        case .keyDown:
            if shouldHideCursor(for: event) {
                NSCursor.setHiddenUntilMouseMoves(true)
            }
        default:
            break
        }
    }

    // MARK: Filtering

    private func shouldHideCursor(for event: CGEvent) -> Bool {
        guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == targetBundleID else {
            return false
        }

        let flags = event.flags
        guard !flags.contains(.maskCommand), !flags.contains(.maskControl) else {
            return false
        }

        let keyCode = Int(event.getIntegerValueField(.keyboardEventKeycode))
        if Self.acceptedEditingKeyCodes.contains(keyCode) {
            return true
        }
        if Self.ignoredKeyCodes.contains(keyCode) {
            return false
        }

        return Self.hasPrintableText(in: event)
    }

    // Reads the event's Unicode payload only to classify it; never stores or logs it.
    private static func hasPrintableText(in event: CGEvent) -> Bool {
        var length = 0
        event.keyboardGetUnicodeString(maxStringLength: 0, actualStringLength: &length, unicodeString: nil)
        guard length > 0, length <= 64 else {
            return false
        }

        var utf16 = [UniChar](repeating: 0, count: length)
        var actualLength = 0
        event.keyboardGetUnicodeString(
            maxStringLength: length,
            actualStringLength: &actualLength,
            unicodeString: &utf16
        )
        let count = min(actualLength, utf16.count)
        guard count > 0 else {
            return false
        }

        let text = String(utf16CodeUnits: utf16, count: count)
        var hasBaseCharacter = false
        for scalar in text.unicodeScalars {
            switch scalar.properties.generalCategory {
            case .control, .format, .surrogate, .privateUse, .unassigned,
                 .spaceSeparator, .lineSeparator, .paragraphSeparator:
                return false
            case .nonspacingMark, .spacingMark, .enclosingMark:
                continue
            default:
                hasBaseCharacter = true
            }
        }
        return hasBaseCharacter
    }

    // MARK: Tap lifecycle

    private func handleTapDisabled(_ eventType: CGEventType) {
        let reason = eventType == .tapDisabledByTimeout ? "timeout" : "user input"
        NSCursor.setHiddenUntilMouseMoves(false)

        guard let tap = eventTap else {
            failFast("[T3Cursor] event tap disabled by \(reason) without a tap reference; exiting")
        }
        CGEvent.tapEnable(tap: tap, enable: true)
        guard CGEvent.tapIsEnabled(tap: tap) else {
            failFast("[T3Cursor] event tap could not be re-enabled after \(reason); exiting")
        }
        writeStderr("[T3Cursor] event tap re-enabled after \(reason)")
    }

    // MARK: Reset triggers

    private func resetCursor() {
        NSCursor.setHiddenUntilMouseMoves(false)
    }

    private func installWorkspaceObservers() {
        let center = NSWorkspace.shared.notificationCenter
        let target = targetBundleID

        observerTokens.append(center.addObserver(
            forName: NSWorkspace.didDeactivateApplicationNotification,
            object: nil,
            queue: .main
        ) { [weak self] notification in
            if let application = notification.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
               application.bundleIdentifier != target {
                return
            }
            self?.resetCursor()
        })

        observerTokens.append(center.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            if NSWorkspace.shared.frontmostApplication?.bundleIdentifier != target {
                self?.resetCursor()
            }
        })

        for name in [NSWorkspace.sessionDidResignActiveNotification, NSWorkspace.willSleepNotification] {
            observerTokens.append(center.addObserver(
                forName: name,
                object: nil,
                queue: .main
            ) { [weak self] _ in
                self?.resetCursor()
            })
        }
    }

    private func installSignalHandlers() {
        for signalNumber in [SIGTERM, SIGINT] {
            signal(signalNumber, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: signalNumber, queue: .main)
            source.setEventHandler { [weak self] in
                guard let self else {
                    NSCursor.setHiddenUntilMouseMoves(false)
                    exit(EXIT_SUCCESS)
                }
                self.shutdown()
            }
            source.resume()
            signalSources.append(source)
        }
    }

    private func shutdown() -> Never {
        cleanUp()
        exit(EXIT_SUCCESS)
    }

    private func cleanUp() {
        guard !didCleanUp else {
            return
        }
        didCleanUp = true

        NSCursor.setHiddenUntilMouseMoves(false)

        let center = NSWorkspace.shared.notificationCenter
        for token in observerTokens {
            center.removeObserver(token)
        }
        observerTokens.removeAll()

        for source in signalSources {
            source.cancel()
        }
        signalSources.removeAll()

        if let source = runLoopSource {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), source, CFRunLoopMode.commonModes)
            runLoopSource = nil
        }
        if let tap = eventTap {
            CGEvent.tapEnable(tap: tap, enable: false)
            CFMachPortInvalidate(tap)
            eventTap = nil
        }
    }
}

// MARK: - Entry points

private func requestInputMonitoringAccess() -> Never {
    // Print before requesting: the TCC prompt can block this process until answered.
    writeStderr("""
    T3Cursor: нет доступа Input Monitoring.
    Добавьте T3Cursor.app (~/Applications/T3Cursor.app) в System Settings -> Privacy & Security -> Input Monitoring,
    затем перезапустите его командой t3cursor restart
    """)
    let granted = CGRequestListenEventAccess()
    if granted {
        writeStderr("T3Cursor: доступ Input Monitoring выдан; перезапустите T3Cursor.")
    }
    exit(EXIT_FAILURE)
}

private func runAgent() -> Never {
    do {
        let api = try CGSPrivateAPI.load()
        let connectionID = try api.mainConnectionID()
        try api.setCursorInBackground(connectionID: connectionID)
    } catch {
        failFast("T3Cursor: CGS private API error: \(error.localizedDescription)")
    }

    guard CGPreflightListenEventAccess() else {
        requestInputMonitoringAccess()
    }

    let hider = CursorHider()
    do {
        try hider.start()
    } catch {
        failFast("T3Cursor: failed to start event tap: \(error.localizedDescription)")
    }
    hider.run()
}

private func runCheck() -> Bool {
    print("T3Cursor check (без запроса разрешений)")

    let cgsOK: Bool
    do {
        let api = try CGSPrivateAPI.load()
        let connectionID = try api.mainConnectionID()
        try api.setCursorInBackground(connectionID: connectionID)
        print("[1/3] CGS private API: OK (CGSMainConnectionID + CGSSetConnectionProperty: SetsCursorInBackground)")
        cgsOK = true
    } catch {
        print("[1/3] CGS private API: FAILED (\(error.localizedDescription))")
        cgsOK = false
    }

    let listenAccess = CGPreflightListenEventAccess()
    if listenAccess {
        print("[2/3] Input Monitoring (CGPreflightListenEventAccess): granted")
    } else {
        print("[2/3] Input Monitoring (CGPreflightListenEventAccess): NOT granted (запрос в --check не выполняется)")
    }

    let tapOK: Bool
    if listenAccess {
        if probeEventTap() {
            print("[3/3] CGEventTap probe: OK (cgSessionEventTap + headInsertEventTap + listenOnly + keyDown)")
            tapOK = true
        } else {
            print("[3/3] CGEventTap probe: FAILED (CGEvent.tapCreate вернул nil или tap выключен)")
            tapOK = false
        }
    } else {
        print("[3/3] CGEventTap probe: SKIPPED (нужен Input Monitoring)")
        tapOK = false
    }

    let allOK = cgsOK && listenAccess && tapOK
    print(allOK ? "T3Cursor check: OK" : "T3Cursor check: FAILED")
    return allOK
}

@main
private enum T3CursorMain {
    static func main() {
        let application = NSApplication.shared
        _ = application.setActivationPolicy(.prohibited)

        let arguments = Array(CommandLine.arguments.dropFirst())
        if arguments.isEmpty {
            runAgent()
        }
        if arguments == ["--check"] {
            let passed = runCheck()
            fflush(stdout)
            exit(passed ? EXIT_SUCCESS : EXIT_FAILURE)
        }

        writeStderr("Использование: T3Cursor [--check]")
        exit(EXIT_FAILURE)
    }
}
