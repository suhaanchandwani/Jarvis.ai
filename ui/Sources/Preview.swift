import SwiftUI

#if DEBUG
#Preview("Jarvis overlay") {
    OverlayView(model: Model(), onDismiss: {})
        .frame(width: 1100, height: 740)
        .preferredColorScheme(.dark)
}

#Preview("Notch menu") {
    NotchMenu(model: {
        let m = Model()
        m.notchOpen = true
        return m
    }(), onOpen: {})
    .frame(width: 320, height: 330)
    .preferredColorScheme(.dark)
}
#endif
