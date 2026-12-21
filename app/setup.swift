// First-launch setup for the packaged app (the .dmg). A copy built by app/build.sh has no
// setup.sh in its Resources, and everything here is skipped: install.sh already did it.
//   --quiet      no dialogs (used by CI)
//   --uninstall  remove what setup added, then quit
import AppKit

enum Setup {
    static let script = Bundle.main.path(forResource: "setup", ofType: "sh")
    static var packaged: Bool { script != nil }
    private static let quiet = CommandLine.arguments.contains("--quiet")
    private static let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
    private static let claude = NSString(string: "~/.claude").expandingTildeInPath
    private static let marker = claude + "/claude-voice-app-version"

    /// Runs before anything reads ~/.claude. Quits the app when it can't be set up.
    static func runIfNeeded() {
        guard packaged else { return }
        if CommandLine.arguments.contains("--uninstall") {
            exit(run("uninstall").ok ? 0 : 1)
        }
        // On the disk image, or run by macOS from a read-only copy: the login item would point nowhere.
        let volume = try? Bundle.main.bundleURL.resourceValues(forKeys: [.volumeIsReadOnlyKey])
        if volume?.volumeIsReadOnly == true {
            tell("Move Claude Voice to Applications first",
                 "Drag Claude Voice onto the Applications folder, then open it from there.")
            exit(1)
        }
        // A copy built from source, or an older version, would show a second island.
        for other in NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "")
        where other != .current { other.terminate() }

        let installed = (try? String(contentsOfFile: marker, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
        if installed == version, FileManager.default.fileExists(atPath: claude + "/hooks/speak-reply.py") { return }

        // /usr/bin/python3 only works once Apple's command line tools are there.
        guard command("/usr/bin/xcode-select", ["-p"]).ok else {
            if tell("Claude Voice needs Apple's command line tools",
                    "They include Python 3, which reads the replies. Install them, then open Claude Voice again.",
                    buttons: ["Install", "Quit"]) == .alertFirstButtonReturn {
                _ = command("/usr/bin/xcode-select", ["--install"])
            }
            exit(1)
        }
        let result = run("install")
        guard result.ok else {
            tell("Claude Voice could not be set up", result.output)
            exit(1)
        }
        if installed == nil {
            tell("Claude Voice is ready",
                 "Your next Claude Code reply will be read out loud. It starts at login; Mute, voices and Uninstall are in the menu bar icon.")
        }
    }

    /// Menu bar > Uninstall. Leaves the voice list and the ElevenLabs key.
    static func uninstall() {
        guard tell("Uninstall Claude Voice?",
                   "Replies will no longer be read out loud, and the app moves to the Trash. Your voice list and ElevenLabs key are kept.",
                   buttons: ["Uninstall", "Cancel"]) == .alertFirstButtonReturn else { return }
        let result = run("uninstall")
        guard result.ok else {
            tell("Claude Voice could not be uninstalled", result.output)
            return
        }
        try? FileManager.default.trashItem(at: Bundle.main.bundleURL, resultingItemURL: nil)
        NSApp.terminate(nil)
    }

    private static func run(_ mode: String) -> (ok: Bool, output: String) {
        command("/bin/zsh", [script!, mode, version, Bundle.main.executablePath!])
    }

    private static func command(_ path: String, _ args: [String]) -> (ok: Bool, output: String) {
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: path)
        p.arguments = args
        p.standardOutput = pipe
        p.standardError = pipe
        do { try p.run() } catch { return (false, error.localizedDescription) }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return (p.terminationStatus == 0, String(decoding: data, as: UTF8.self))
    }

    @discardableResult
    private static func tell(_ title: String, _ text: String, buttons: [String] = ["OK"]) -> NSApplication.ModalResponse {
        if quiet {
            FileHandle.standardError.write(Data("\(title): \(text)\n".utf8))
            return .cancel
        }
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = text
        buttons.forEach { alert.addButton(withTitle: $0) }
        NSApplication.shared.setActivationPolicy(.accessory)
        NSApp.activate(ignoringOtherApps: true)
        return alert.runModal()
    }
}
