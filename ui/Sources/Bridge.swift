import Foundation
import Network

/// JSON-lines client to the Python side (jarvis/ui.py). Quits the app when Python goes away.
final class Bridge {
    var onEvent: (([String: Any]) -> Void)?
    var onClosed: (() -> Void)?

    private let port: UInt16
    private let queue = DispatchQueue(label: "jarvis.bridge")
    private var conn: NWConnection?
    private var buffer = Data()
    private var everConnected = false
    private var attempts = 0
    private var closed = false

    init(port: Int) { self.port = UInt16(clamping: port) }

    func connect() {
        guard port != 0, let p = NWEndpoint.Port(rawValue: port) else { return }
        let c = NWConnection(host: "127.0.0.1", port: p, using: .tcp)
        conn = c
        c.stateUpdateHandler = { [weak self] st in
            guard let self else { return }
            switch st {
            case .ready:
                self.everConnected = true
                self.receive()
            case .failed, .cancelled:
                self.handleClose()
            default:
                break
            }
        }
        c.start(queue: queue)
    }

    private func handleClose() {
        guard !closed else { return }
        if everConnected || attempts > 40 {
            closed = true
            DispatchQueue.main.async { self.onClosed?() }
        } else {
            attempts += 1
            queue.asyncAfter(deadline: .now() + 0.25) { [weak self] in self?.connect() }
        }
    }

    private func receive() {
        conn?.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            guard let self else { return }
            if let data, !data.isEmpty {
                self.buffer.append(data)
                self.drain()
            }
            if isComplete || error != nil {
                self.handleClose()
                return
            }
            self.receive()
        }
    }

    private func drain() {
        while let nl = buffer.firstIndex(of: 0x0A) {
            let line = buffer.subdata(in: buffer.startIndex..<nl)
            buffer.removeSubrange(buffer.startIndex...nl)
            guard !line.isEmpty,
                  let obj = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
            DispatchQueue.main.async { self.onEvent?(obj) }
        }
    }

    func send(_ obj: [String: Any]) {
        guard let c = conn, var data = try? JSONSerialization.data(withJSONObject: obj) else { return }
        data.append(0x0A)
        c.send(content: data, completion: .contentProcessed { _ in })
    }
}
