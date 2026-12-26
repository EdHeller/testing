import XCTest

/// Plays the real app: wins the first level, starts a run, and checks that progress survives a restart.
final class PlayTest: XCTestCase {
    private let app = XCUIApplication()

    private func picture(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// A card with two lines is one button, with the lines joined by commas.
    private func text(_ label: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label == %@ OR label BEGINSWITH %@ OR label ENDSWITH %@", label, label + ", ", ", " + label)).firstMatch
    }

    /// Starts the app and reports how long the menu takes to appear.
    private func start(_ arguments: [String], expecting label: String) {
        app.launchArguments = arguments
        app.launch()
        let began = Date()
        see(label, wait: 300)
        print("TIMING: menu shown \(String(format: "%.1f", Date().timeIntervalSince(began))) s after launch \(arguments)")
    }

    private func see(_ label: String, wait: TimeInterval) {
        if text(label).waitForExistence(timeout: wait) { return }
        picture("9-failed")
        let labels = app.debugDescription.components(separatedBy: "\n").filter { $0.contains("label:") }
            .map { $0.trimmingCharacters(in: .whitespaces) }.joined(separator: " ~ ")
        XCTFail("no \"\(label)\" on screen: \(labels.prefix(1200))")
    }

    private func tap(_ label: String, wait: TimeInterval = 30) {
        see(label, wait: wait)
        text(label).tap()
    }

    func testPlay() {
        continueAfterFailure = false
        start([], expecting: "Campaign")  // a new simulator needs a while for its first web page
        app.terminate()
        start(["--reset"], expecting: "0 of 279 levels cleared")
        picture("1-menu")
        tap("Campaign")
        sleep(1)
        picture("2-levels")
        tap("1. Creaky Station")
        see("Restart", wait: 30)
        sleep(1)
        picture("3-level")

        // Pull back and to the lower left, then let go.
        let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.64, dy: 0.5))
        from.press(forDuration: 0.1, thenDragTo: from.withOffset(CGVector(dx: -125, dy: 45)), withVelocity: .slow, thenHoldForDuration: 0.2)
        picture("4-shot")
        see("Cleared", wait: 60)
        sleep(1)
        picture("5-cleared")
        tap("Levels")
        tap("Back")

        tap("New endless run")
        sleep(1)
        picture("6-shop")
        tap("Go to stage 1")
        see("Stage 1", wait: 90)
        sleep(1)
        picture("7-stage")

        app.terminate()
        start([], expecting: "1 of 279 levels cleared")
        see("Continue run", wait: 5)
        picture("8-restarted")
    }
}
