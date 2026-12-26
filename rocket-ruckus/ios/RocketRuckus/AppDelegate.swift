import AVFoundation
import UIKit
import WebKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        // Used by the UI test to start afresh.
        if CommandLine.arguments.contains("--reset") { UserDefaults.standard.removeObject(forKey: GameViewController.savesKey) }
        // Play along with the player's music, and respect the silent switch.
        try? AVAudioSession.sharedInstance().setCategory(.ambient)
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = GameViewController()
        window?.makeKeyAndVisible()
        return true
    }
}

/// Shows game.html, which holds the whole game, and gives it what a web page lacks: lasting saves and vibration.
/// game.html is built from the Android app's source code by engine/. No network is used.
final class GameViewController: UIViewController, WKScriptMessageHandler, WKNavigationDelegate {
    static let savesKey = "saves"
    private var web: WKWebView!
    private let thump = UIImpactFeedbackGenerator(style: .medium)

    override var prefersStatusBarHidden: Bool { true }
    override var supportedInterfaceOrientations: UIInterfaceOrientationMask { .portrait }
    /// The first swipe near the home bar belongs to the game.
    override var preferredScreenEdgesDeferringSystemGestures: UIRectEdge { .bottom }

    override func viewDidLoad() {
        super.viewDidLoad()
        let night = UIColor(named: "Night")
        view.backgroundColor = night

        let settings = WKWebViewConfiguration()
        settings.mediaTypesRequiringUserActionForPlayback = []
        settings.userContentController.add(self, name: "save")
        settings.userContentController.add(self, name: "thump")

        web = WKWebView(frame: view.bounds, configuration: settings)
        web.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        web.isOpaque = false
        web.backgroundColor = night
        web.scrollView.isScrollEnabled = false
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.allowsLinkPreview = false
        web.navigationDelegate = self
        view.addSubview(web)
        load()
    }

    private func load() {
        let saves = UserDefaults.standard.dictionary(forKey: Self.savesKey) as? [String: String] ?? [:]
        let json = (try? JSONSerialization.data(withJSONObject: saves)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        let scripts = web.configuration.userContentController
        scripts.removeAllUserScripts()
        scripts.addUserScript(WKUserScript(source: "window.savedGame = \(json);", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let page = Bundle.main.url(forResource: "game", withExtension: "html")!
        web.loadFileURL(page, allowingReadAccessTo: page)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        switch message.name {
        case "save":
            guard let pair = message.body as? [String], pair.count == 2 else { return }
            var saves = UserDefaults.standard.dictionary(forKey: Self.savesKey) ?? [:]
            saves[pair[0]] = pair[1]
            UserDefaults.standard.set(saves, forKey: Self.savesKey)
        case "thump":
            thump.impactOccurred()
        default:
            break
        }
    }

    /// iOS may stop the page while the app is in the background. Start it again, with the latest saves.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { load() }
}
