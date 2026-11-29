import Carbon
import Foundation

/// Global Option+Space via Carbon hot keys. Works without Accessibility permission
/// and reports both press and release so we can do hold-to-talk.
final class HotKey {
    private var hotKeyRef: EventHotKeyRef?
    private var handlerRef: EventHandlerRef?
    private let keyCode: UInt32
    private let modifiers: UInt32
    let onPress: () -> Void
    let onRelease: () -> Void

    init(keyCode: UInt32 = UInt32(kVK_Space), modifiers: UInt32 = UInt32(optionKey),
         onPress: @escaping () -> Void, onRelease: @escaping () -> Void) {
        self.keyCode = keyCode
        self.modifiers = modifiers
        self.onPress = onPress
        self.onRelease = onRelease

        var specs = [
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased)),
        ]
        let me = Unmanaged.passUnretained(self).toOpaque()
        InstallEventHandler(GetApplicationEventTarget(), { _, event, userData -> OSStatus in
            guard let event, let userData else { return noErr }
            let hk = Unmanaged<HotKey>.fromOpaque(userData).takeUnretainedValue()
            switch GetEventKind(event) {
            case UInt32(kEventHotKeyPressed): DispatchQueue.main.async { hk.onPress() }
            case UInt32(kEventHotKeyReleased): DispatchQueue.main.async { hk.onRelease() }
            default: break
            }
            return noErr
        }, specs.count, &specs, me, &handlerRef)

        setEnabled(true)
    }

    func setEnabled(_ on: Bool) {
        if on {
            guard hotKeyRef == nil else { return }
            let id = EventHotKeyID(signature: 0x4A52_5653, id: 1)  // "JRVS"
            RegisterEventHotKey(keyCode, modifiers, id, GetApplicationEventTarget(), 0, &hotKeyRef)
        } else if let ref = hotKeyRef {
            UnregisterEventHotKey(ref)
            hotKeyRef = nil
        }
    }

    deinit {
        setEnabled(false)
        if let handlerRef { RemoveEventHandler(handlerRef) }
    }
}
