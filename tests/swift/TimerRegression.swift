import Foundation

@main
struct TimerRegression {
    static func main() {
        let now = Date(timeIntervalSince1970: 1_700_000_000)
        let epoch = now.timeIntervalSince1970

        // A delayed relative snapshot cannot extend its authoritative deadline.
        precondition(Model.timerDeadline(endsUnix: epoch - 2, seconds: 8, now: now) == nil)
        precondition(Model.timerDeadline(endsUnix: epoch, seconds: 8, now: now) == nil)
        precondition(Model.timerDeadline(endsUnix: epoch + 2, seconds: 8, now: now)
                     == now.addingTimeInterval(2))

        // Support legacy relative updates as well as explicit timer clearing.
        precondition(Model.timerDeadline(endsUnix: 0, seconds: 8, now: now)
                     == now.addingTimeInterval(8))
        precondition(Model.timerDeadline(endsUnix: 0, seconds: 0, now: now) == nil)
        print("Native timer deadline regression passed.")
    }
}
