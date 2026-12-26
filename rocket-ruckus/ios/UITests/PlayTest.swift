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

    private func text(_ label: String) -> XCUIElement {
        app.webViews.descendants(matching: .any).matching(NSPredicate(format: "label == %@", label)).firstMatch
    }

    private func tap(_ label: String, wait: TimeInterval = 15) {
        let e = text(label)
        XCTAssertTrue(e.waitForExistence(timeout: wait), "no \(label)")
        e.tap()
    }

    func testPlay() {
        continueAfterFailure = false
        app.launchArguments = ["--reset"]
        app.launch()
        XCTAssertTrue(text("0 of 279 levels cleared").waitForExistence(timeout: 60))
        picture("1-menu")
        tap("Campaign")
        sleep(1)
        picture("2-levels")
        tap("1. Creaky Station")
        XCTAssertTrue(text("Drag back anywhere, then let go to fire").waitForExistence(timeout: 10))
        sleep(1)
        picture("3-level")

        // Pull back and to the lower left, then let go.
        let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.64, dy: 0.5))
        from.press(forDuration: 0.1, thenDragTo: from.withOffset(CGVector(dx: -125, dy: 45)), withVelocity: .slow, thenHoldForDuration: 0.2)
        picture("4-shot")
        XCTAssertTrue(text("Cleared").waitForExistence(timeout: 20), "the first shot should win")
        sleep(1)
        picture("5-cleared")
        tap("Levels")
        tap("Back")

        tap("New endless run")
        sleep(1)
        picture("6-shop")
        tap("Go to stage 1")
        XCTAssertTrue(text("Stage 1").waitForExistence(timeout: 40), "the stage was not built")
        sleep(1)
        picture("7-stage")

        app.terminate()
        app.launchArguments = []
        app.launch()
        XCTAssertTrue(text("1 of 279 levels cleared").waitForExistence(timeout: 60), "progress was lost")
        XCTAssertTrue(text("Continue run").exists)
        picture("8-restarted")
    }
}
