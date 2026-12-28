// Claude Voice: controls for speak-reply.py in a floating pill, a notch island (experimental), and the menu bar.
// Talks to the hook only through files in ~/.claude:
//   tts-off          exists = muted
//   tts-voice        ElevenLabs voice id, or "say" for the macOS voice
//   tts-volume       Claude Voice's own volume in percent, 5 to 100 (absent = 100); the hook follows it live
//   tts-voices.json        your voice list, shared with the hook; if absent, hooks/tts-voices.json (the default)
//   tts-cache/last.json    the last reply, which Replay plays again (speak-reply.py --replay)
//   tts-cache/history/     the last 20 replies, one <id>.json each (speak-reply.py --replay <id>)
//   tts-origin.json  written by the hook: {"link": "t3code://…", "project": "…", "speaking": bool,
//                    "levels": [0..1], "levelHz": 30, "started": unix time}  (levels only for ElevenLabs audio)
// Build and install: app/build.sh (or ./install.sh at the repo root). The .dmg: app/build-dmg.sh
import AppKit
import Combine
import SwiftUI

let home = ProcessInfo.processInfo.environment["CLAUDE_DIR"] ?? NSString(string: "~/.claude").expandingTildeInPath
let muteFile = home + "/tts-off"
let voiceFile = home + "/tts-voice"
let volumeFile = home + "/tts-volume"
let originFile = home + "/tts-origin.json"

let lastFile = home + "/tts-cache/last.json"
let historyDir = home + "/tts-cache/history"

/// One reply in the history, newest first in the menus.
struct PastReply: Identifiable {
    let id: String
    let project: String
    let text: String
    let at: Date
    let link: URL?

    private static let time: DateFormatter = {
        let f = DateFormatter()
        f.dateStyle = .none
        f.timeStyle = .short
        return f
    }()
    private static let day: DateFormatter = {
        let f = DateFormatter()
        f.dateStyle = .short
        f.timeStyle = .short
        f.doesRelativeDateFormatting = true  // "Yesterday, 10:42"
        return f
    }()

    var when: String { (Calendar.current.isDateInToday(at) ? Self.time : Self.day).string(from: at) }
    var line: String { text.split(whereSeparator: \.isWhitespace).joined(separator: " ") }
    /// One line, for the menu bar.
    var label: String {
        return "\(when) · \(project) · " + (line.count > 60 ? line.prefix(59).trimmingCharacters(in: .whitespaces) + "…" : line)
    }

    static func load() -> [PastReply] {
        let names = (try? FileManager.default.contentsOfDirectory(atPath: historyDir)) ?? []
        return names.filter { $0.hasSuffix(".json") }.sorted(by: >).compactMap { name in
            guard let data = FileManager.default.contents(atPath: historyDir + "/" + name),
                  let info = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let text = info["text"] as? String, let at = info["at"] as? Double else { return nil }
            return PastReply(id: String(name.dropLast(5)), project: info["project"] as? String ?? "?",
                             text: text, at: Date(timeIntervalSince1970: at),
                             link: (info["link"] as? String).flatMap(URL.init(string:)))
        }
    }
}

struct Voice: Identifiable, Hashable, Decodable {
    let id: String
    let name: String
    let kind: String
    var label: String { "\(name) · \(kind)" }
}

Setup.runIfNeeded()  // first: it puts the voice list in place

// Read once at launch; edit ~/.claude/tts-voices.json and restart the app to change it.
let voices: [Voice] = {
    let mine = home + "/tts-voices.json"
    let url = URL(fileURLWithPath: FileManager.default.fileExists(atPath: mine) ? mine : home + "/hooks/tts-voices.json")
    let list = (try? Data(contentsOf: url)).flatMap { try? JSONDecoder().decode([Voice].self, from: $0) } ?? []
    return list.isEmpty ? [Voice(id: "say", name: "Mac voice", kind: "Offline")] : list
}()

/// Identity of a file's current content. The hook and the app replace files whole, so any change shows here.
struct FileStamp: Equatable {
    var inode: UInt64 = 0, size: Int64 = -1, seconds = 0, nanoseconds = 0

    init(_ path: String) {
        var s = stat()
        guard stat(path, &s) == 0 else { return }  // absent: the defaults
        inode = s.st_ino
        size = s.st_size
        seconds = s.st_mtimespec.tv_sec
        nanoseconds = s.st_mtimespec.tv_nsec
    }
}

final class Store: ObservableObject {
    @Published var muted = false
    @Published var voiceID = voices[0].id
    @Published var project: String?
    @Published var link: URL?
    @Published var speaking = false
    @Published var hasLast = false
    @Published var history: [PastReply] = []
    /// The earlier replies are open under the pill (the island keeps its own: NotchState.history).
    @Published var pillHistory = false
    /// "reply" (a session's reply) or "request" (text an agent sent to be read in full).
    @Published var kind = "reply"
    @Published var title: String?
    @Published var part = 0
    @Published var parts = 0
    /// Percent, 5 to 100.
    @Published var volume = 100.0
    /// The volume slider is being dragged: the island stays open, even with the pointer off it.
    @Published var volumeHeld = false
    var isRequest: Bool { kind == "request" }
    /// When the hook last skipped something because replies are muted (unix time, 0 = never).
    var mutedAttempt = 0.0
    // Loudness of the reply that is playing, sampled levelHz times a second from `started`.
    var levels: [Double] = []
    var levelHz = 30.0
    var started = 0.0

    /// Loudness 0..1 at a moment of the playing reply, or nil when there is none (macOS voice).
    func level(at date: Date, lagFrames: Double = 0) -> Double? {
        guard !levels.isEmpty else { return nil }
        let x = (date.timeIntervalSince1970 - started) * levelHz - lagFrames
        guard x >= 0 else { return 0 }
        let i = Int(x)
        guard i + 1 < levels.count else { return i < levels.count ? levels[i] : 0 }
        let f = x - Double(i)
        return levels[i] * (1 - f) + levels[i + 1] * f
    }

    var voice: Voice { voices.first { $0.id == voiceID } ?? voices[0] }

    private var stamps: [String: FileStamp] = [:]
    private var originSpeaking = false

    /// True when the file is not the one read last time (always true the first time).
    private func changed(_ path: String) -> Bool {
        let now = FileStamp(path)
        if stamps[path] == now { return false }
        stamps[path] = now
        return true
    }

    /// Cheap when nothing changed: six stat calls. The origin file holds up to 160 s of levels.
    func reload() {
        let m = FileManager.default.fileExists(atPath: muteFile)
        if m != muted { muted = m }
        if changed(voiceFile) {
            let v = (try? String(contentsOfFile: voiceFile, encoding: .utf8))?
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let vid = (v?.isEmpty == false ? v! : voices[0].id)
            if vid != voiceID { voiceID = vid }
        }
        if changed(volumeFile) {
            let vol = (try? String(contentsOfFile: volumeFile, encoding: .utf8))
                .flatMap { Double($0.trimmingCharacters(in: .whitespacesAndNewlines)) }
                .map { min(100, max(5, $0.rounded())) } ?? 100
            if vol != volume { volume = vol }
        }
        if changed(originFile) { readOrigin() }
        let h = FileManager.default.fileExists(atPath: lastFile)
        if h != hasLast { hasLast = h }
        if changed(historyDir) { history = PastReply.load() }  // a folder changes when a file in it is added or replaced
        let s = originSpeaking && !muted
        if s != speaking { speaking = s }
    }

    private func readOrigin() {
        let info = (try? Data(contentsOf: URL(fileURLWithPath: originFile)))
            .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        let p = info?["project"] as? String
        if p != project { project = p }
        let l = (info?["link"] as? String).flatMap(URL.init(string:))
        if l != link { link = l }
        levels = info?["levels"] as? [Double] ?? []
        levelHz = info?["levelHz"] as? Double ?? 30
        started = info?["started"] as? Double ?? 0
        mutedAttempt = info?["mutedAttempt"] as? Double ?? 0
        let k = info?["kind"] as? String ?? "reply"
        if k != kind { kind = k }
        let t = info?["title"] as? String
        if t != title { title = t }
        let pa = info?["part"] as? Int ?? 0, ps = info?["parts"] as? Int ?? 0
        if pa != part { part = pa }
        if ps != parts { parts = ps }
        originSpeaking = info?["speaking"] as? Bool ?? false
    }

    func setMuted(_ on: Bool) {
        if on {
            FileManager.default.createFile(atPath: muteFile, contents: nil)
            stop()
        } else {
            try? FileManager.default.removeItem(atPath: muteFile)
        }
        reload()
    }

    func setVoice(_ v: Voice) {
        try? v.id.write(toFile: voiceFile, atomically: true, encoding: .utf8)
        reload()
        // Let the new voice say a line, unless a reply is playing (it would talk over it).
        if !speaking && !muted { preview() }
    }

    /// Saved as it moves; the reply that is playing follows it within a tenth of a second.
    func setVolume(_ v: Double) {
        let vol = min(100, max(5, v.rounded()))
        if vol == volume { return }  // a drag reports many positions per percent
        volume = vol
        try? String(Int(vol)).write(toFile: volumeFile, atomically: true, encoding: .utf8)
    }

    /// The slider was let go: with nothing playing, say a line at the new level.
    func volumeSettled() {
        if !speaking && !muted { preview() }
    }

    /// The menu bar icon, which shows both.
    var statusSymbol: String { muted ? "speaker.slash.fill" : volumeSymbol }

    var volumeSymbol: String {
        volume < 34 ? "speaker.wave.1.fill" : volume < 67 ? "speaker.wave.2.fill" : "speaker.wave.3.fill"
    }

    var hookProcess: Process?

    /// Runs speak-reply.py with a mode flag, replacing whatever it was already playing for us.
    func runHook(_ flags: String...) {
        hookQueue.async { [self] in
            hookProcess?.terminate()
            runStop()
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = [home + "/hooks/speak-reply.py"] + flags
            try? p.run()
            hookProcess = p
        }
    }

    func preview() { runHook("--preview") }
    func replay() { runHook("--replay") }
    func replay(_ past: PastReply) { runHook("--replay", past.id) }

    /// Hook commands run here, one at a time and in order, never on the main thread.
    private let hookQueue = DispatchQueue(label: "claude-voice.hook", qos: .userInitiated)

    /// Stops the playing reply and cancels any already queued: what speak-reply.py --stop does
    /// (keep the two in step), without the wait for Python to start.
    private func runStop() {
        try? "\(Date().timeIntervalSince1970)".write(toFile: home + "/tts-stopped-at", atomically: true, encoding: .utf8)
        let players = home + "/tts-players"
        for name in (try? FileManager.default.contentsOfDirectory(atPath: players)) ?? [] {
            if let pid = pid_t(name), pid > 0 { kill(pid, SIGTERM) }
            try? FileManager.default.removeItem(atPath: players + "/" + name)
        }
    }

    func stop() { hookQueue.async { [self] in runStop() } }

    func goToOrigin() {
        if let link { NSWorkspace.shared.open(link) }
    }
}

// MARK: - Floating panel

/// Lets the panel be dragged from any spot that isn't a control.
struct DragArea: NSViewRepresentable {
    final class View: NSView {
        override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }
    }
    func makeNSView(context: Context) -> NSView { View() }
    func updateNSView(_: NSView, context: Context) {}
}

/// Whether this copy of the voice animation is on screen. The island keeps its closed and
/// open rows both in the tree (they cross-fade), and the pill's window may be hidden; a copy
/// that can't be seen must not tick, or every frame recomposites the window for nothing.
private struct AnimateKey: EnvironmentKey { static let defaultValue = true }
extension EnvironmentValues {
    var animateVoice: Bool {
        get { self[AnimateKey.self] }
        set { self[AnimateKey.self] = newValue }
    }
}

/// Frame rate for the voice animation. The loudness track is sampled 30 times a second, so
/// drawing faster than that only interpolates and costs WindowServer time.
let voiceFPS = 30.0

struct Bars: View {
    @ObservedObject var store: Store
    var scale: CGFloat = 1
    @Environment(\.animateVoice) private var visible
    @Environment(\.colorScheme) private var scheme
    static let size = CGSize(width: 27, height: 22)

    var body: some View {
        if store.speaking && visible {
            MovingBars(store: store, scale: scale, dark: scheme == .dark)
                .frame(width: Self.size.width, height: Self.size.height)
        } else {
            HStack(spacing: 3) {
                ForEach(0..<5, id: \.self) { _ in Capsule().fill(.foreground).frame(width: 3, height: 4) }
            }
            .frame(width: Self.size.width, height: Self.size.height)
            .scaleEffect(scale)
        }
    }
}

/// The bars while something plays: five layers moved by a timer. A SwiftUI TimelineView redrew
/// and laid out the whole island 30 times a second, at 13 times the CPU.
private struct MovingBars: NSViewRepresentable {
    let store: Store
    let scale: CGFloat
    let dark: Bool

    func makeNSView(context: Context) -> View { View(store: store) }
    func updateNSView(_ view: View, context: Context) {
        view.scale = scale
        view.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        view.tint()
    }

    final class View: NSView {
        // Middle bars swing most; each bar trails the one before it by a frame, so the row ripples.
        private static let weights = [0.55, 0.8, 1.0, 0.8, 0.55]
        private let store: Store
        private let bars = weights.map { _ in CALayer() }
        private var timer: Timer?
        var scale: CGFloat = 1

        init(store: Store) {
            self.store = store
            super.init(frame: .zero)
            wantsLayer = true
            for bar in bars {
                bar.cornerRadius = 1.5
                layer?.addSublayer(bar)
            }
        }
        required init?(coder: NSCoder) { fatalError("not used") }

        override func hitTest(_: NSPoint) -> NSView? { nil }  // clicks belong to the island
        override func viewDidChangeEffectiveAppearance() { tint() }  // also when the accent colour changes
        override func layout() { super.layout(); move() }

        /// Runs only while the view is in a window: SwiftUI removes it when nothing plays.
        override func viewDidMoveToWindow() {
            timer?.invalidate()
            timer = nil
            guard window != nil else { return }
            let t = Timer(timeInterval: 1 / voiceFPS, repeats: true) { [weak self] _ in self?.move() }
            RunLoop.main.add(t, forMode: .common)
            timer = t
        }

        func tint() {
            effectiveAppearance.performAsCurrentDrawingAppearance {
                for bar in bars { bar.backgroundColor = NSColor.controlAccentColor.cgColor }
            }
        }

        private func move() {
            let date = Date()
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            for (i, bar) in bars.enumerated() {
                let level = store.level(at: date, lagFrames: Double(abs(i - 2)))
                    // macOS voice: no levels to read, so a calm idle motion.
                    ?? (0.35 + 0.25 * sin(date.timeIntervalSinceReferenceDate * 4 + Double(i) * 0.9))
                let h = (4 + 18 * CGFloat(level * Self.weights[i])) * scale
                let x = bounds.midX + (CGFloat(i) * 6 - Bars.size.width / 2) * scale
                bar.frame = CGRect(x: x, y: bounds.midY - h / 2, width: 3 * scale, height: h)
                bar.cornerRadius = 1.5 * scale
            }
            CATransaction.commit()
        }
    }
}

/// Right-click settings, shared by the pill and the island.
struct SettingsMenu: View {
    @AppStorage("visualizer") private var visualizer = "bars"
    @AppStorage("haptic") private var haptic = 2

    var body: some View {
        Picker("Voice animation", selection: $visualizer) {
            Text("Bars").tag("bars")
            Text("Swirl").tag("swirl")
        }
        Menu("Island haptic") {
            ForEach(Array(App.haptics.enumerated()), id: \.offset) { i, h in
                Button {
                    haptic = i
                    if let p = h.1 { NSHapticFeedbackManager.defaultPerformer.perform(p, performanceTime: .now) }
                } label: {
                    if i == haptic { Label(h.0, systemImage: "checkmark") } else { Text(h.0) }
                }
            }
        }
    }
}

/// The island's voice animation: level bars (default) or the swirl, picked in the right-click menu.
struct VoiceVisual: View {
    @ObservedObject var store: Store
    let large: Bool
    @AppStorage("visualizer") private var visualizer = "bars"

    var body: some View {
        if visualizer == "swirl" {
            Swirl(store: store, size: large ? 30 : 20)
        } else {
            Bars(store: store, scale: large ? 1 : 0.75)
                .foregroundStyle(store.muted ? AnyShapeStyle(.tertiary) : AnyShapeStyle(Color.accentColor))
        }
    }
}

/// A swirling orb, Siri-style: three soft coloured blobs that turn and swell with the voice.
struct Swirl: View {
    @ObservedObject var store: Store
    let size: CGFloat
    private let colors: [Color] = [Color(red: 0.2, green: 0.8, blue: 1.0),
                                   Color(red: 0.75, green: 0.35, blue: 1.0),
                                   Color(red: 0.25, green: 0.45, blue: 1.0)]

    @Environment(\.animateVoice) private var visible

    var body: some View {
        let active = store.speaking && !store.muted
        TimelineView(.animation(minimumInterval: 1 / voiceFPS, paused: !(active && visible))) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            let level = active ? (store.level(at: tl.date) ?? (0.45 + 0.2 * sin(t * 3.1))) : 0.12
            ZStack {
                ForEach(0..<3, id: \.self) { i in
                    let d = Double(i)
                    Ellipse()
                        .fill(colors[i])
                        .frame(width: size * (0.62 + 0.3 * level), height: size * (0.42 + 0.28 * level))
                        .rotationEffect(.radians(t * (1.1 + 0.45 * d) + d * 2.1))
                        .offset(x: cos(t * 1.6 + d * 2.1) * size * 0.1 * (0.4 + level),
                                y: sin(t * 1.3 + d * 1.7) * size * 0.1 * (0.4 + level))
                        .blendMode(.plusLighter)
                }
            }
            .frame(width: size, height: size)
            .blur(radius: size * 0.09)
            .scaleEffect(0.72 + 0.35 * level)
            .opacity(active ? 1 : 0.45)
            .saturation(store.muted ? 0 : 1)
        }
        .frame(width: size, height: size)
    }
}

struct IconButton: View {
    let symbol: String
    let help: String
    var tint: Color = .primary
    var fill: Color?  // a button that is on keeps this behind it
    let action: () -> Void
    @State private var hover = false

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: 28, height: 28)
                .background(Circle().fill(fill ?? .primary.opacity(hover ? 0.1 : 0)))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .onHover { hover = $0 }
        .help(help)
    }
}

struct Panel: View {
    @ObservedObject var store: Store
    @AppStorage("showPanel") private var shown = true
    var body: some View {
        HStack(spacing: 2) {
            Bars(store: store)
                .foregroundStyle(store.muted ? AnyShapeStyle(.tertiary) : AnyShapeStyle(Color.accentColor))
                .padding(.leading, 16)
                .padding(.trailing, 4)
            ControlsRow(store: store, showHistory: $store.pillHistory)
        }
        .environment(\.animateVoice, shown)
        .padding(.leading, 0)
        .padding(.trailing, 10)
        .padding(.vertical, 7)
        .frame(width: 330)
        .background(DragArea())
        // Right-click: the menu bar icon is hidden on some screens, so settings live here too.
        .contextMenu { SettingsMenu() }
        .background(.regularMaterial, in: Capsule())
        .overlay(Capsule().strokeBorder(.primary.opacity(0.08)))
        .animation(.spring(duration: 0.3), value: store.speaking)
        .padding(10)  // room for the shadow
    }
}

/// Session title, voice picker, history, stop or replay, volume, mute. Shared by the pill and the notch.
struct ControlsRow: View {
    @ObservedObject var store: Store
    @Binding var showHistory: Bool
    var barsAfterTitle = false  // the island shows its voice animation between the title and the buttons
    @State private var hoverTitle = false
    @State private var showVolume = false  // the slider is in the title's place; each copy (pill, island) has its own
    @Environment(\.animateVoice) private var visible

    var heading: String {
        store.isRequest ? (store.title ?? "Read aloud") : (store.project ?? "No reply yet")
    }
    var subheading: String {
        if store.muted { return "Muted" }
        if store.isRequest {
            let part = store.parts > 1 ? " · part \(store.part) of \(store.parts)" : ""
            return "Requested by \(store.project ?? "a session") · \(store.voice.name)\(part)"
        }
        return store.speaking ? "Speaking · \(store.voice.name)" : store.voice.name
    }

    var body: some View {
        HStack(spacing: 2) {
            if showVolume {
                VolumeTrack(store: store) { showVolume = false }
            } else {
                titleButton
                if barsAfterTitle {
                    VoiceVisual(store: store, large: true)
                        .padding(.horizontal, 4)
                }
            }

            Menu {
                ForEach(voices) { v in
                    Button { store.setVoice(v) } label: {
                        if v.id == store.voiceID { Label(v.label, systemImage: "checkmark") }
                        else { Text(v.label) }
                    }
                }
            } label: {
                Image(systemName: "person.wave.2.fill")
                    .font(.system(size: 13, weight: .semibold))
                    .frame(width: 28, height: 28)
                    .contentShape(Circle())
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .help("Voice")

            if !store.history.isEmpty {
                IconButton(symbol: "clock", help: "Earlier replies",
                           fill: showHistory ? .primary.opacity(0.16) : nil) { showHistory.toggle() }
            }

            if store.speaking {
                IconButton(symbol: "stop.fill", help: "Stop this reply", action: store.stop)
                    .transition(.scale.combined(with: .opacity))
            } else if store.hasLast && !store.muted {
                IconButton(symbol: "arrow.counterclockwise", help: "Play the last reply again", action: store.replay)
                    .transition(.scale.combined(with: .opacity))
            }

            IconButton(symbol: store.volumeSymbol, help: "Volume", tint: store.muted ? .secondary : .primary,
                       fill: showVolume ? .primary.opacity(0.16) : nil) { showVolume.toggle() }
            IconButton(symbol: "speaker.slash.fill", help: store.muted ? "Unmute replies" : "Mute replies",
                       tint: store.muted ? .white : .primary,
                       fill: store.muted ? .red : nil) { store.setMuted(!store.muted) }
        }
        .animation(.easeOut(duration: 0.15), value: showVolume)
        .onChange(of: visible) { _, now in if !now { showVolume = false } }  // folded: open on the title next time
    }

    private var titleButton: some View {
        Button(action: store.goToOrigin) {
            VStack(alignment: .leading, spacing: 1) {
                Text(heading)
                    .font(.system(size: 12, weight: .semibold))
                    .lineLimit(1)
                Text(subheading)
                    .font(.system(size: 10.5))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(.primary.opacity(hoverTitle && store.link != nil ? 0.08 : 0)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(store.link == nil)
        .onHover { hoverTitle = $0 }
        .help("Go to this session")
    }
}

/// The last 20 replies, all in one list or one project at a time.
struct HistoryPanel: View {
    @ObservedObject var store: Store
    var line = true  // between it and the island's controls
    @AppStorage("historyByProject") private var byProject = false
    @State private var picked: String?
    static let height: CGFloat = 340

    /// Each project once, the one that spoke last first.
    private var projects: [(name: String, count: Int)] {
        var order: [String] = [], counts: [String: Int] = [:]
        for past in store.history {
            if counts[past.project] == nil { order.append(past.project) }
            counts[past.project, default: 0] += 1
        }
        return order.map { ($0, counts[$0]!) }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 2) {
                Text("Earlier replies").font(.system(size: 12, weight: .semibold))
                Spacer(minLength: 0)
                view("list.bullet", "All replies", false)
                view("sidebar.left", "By project", true)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 8)
            if byProject {
                let names = projects
                let current = names.contains { $0.name == picked } ? picked : names.first?.name
                HStack(spacing: 0) {
                    list {
                        ForEach(names, id: \.name) { p in
                            ProjectRow(name: p.name, count: p.count, on: p.name == current) { picked = p.name }
                        }
                    }
                    .frame(width: 166)
                    Rectangle().fill(.primary.opacity(0.1)).frame(width: 1)
                    list {
                        ForEach(store.history.filter { $0.project == current }) { PastRow(store: store, past: $0, named: false) }
                    }
                    .id(current)  // another project starts at its top
                }
            } else {
                list { ForEach(store.history) { PastRow(store: store, past: $0, named: true) } }
            }
        }
        .overlay(alignment: .top) { if line { Rectangle().fill(.primary.opacity(0.1)).frame(height: 1) } }
    }

    /// One of the two ways to see the replies.
    private func view(_ symbol: String, _ help: String, _ value: Bool) -> some View {
        let on = byProject == value
        return Button { byProject = value } label: {
            Image(systemName: symbol)
                .font(.system(size: 13, weight: .medium))
                .foregroundStyle(on ? .primary : .secondary)
                .frame(width: 30, height: 26)
                .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(.primary.opacity(on ? 0.17 : 0)))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(help)
        .accessibilityLabel(help)
        .accessibilityAddTraits(on ? .isSelected : [])
    }

    private func list<Rows: View>(@ViewBuilder _ rows: () -> Rows) -> some View {
        ScrollView {
            VStack(spacing: 0, content: rows).padding(.horizontal, 8).padding(.bottom, 16)
        }
        // Rows fade out at the bottom, clear of the island's round corners.
        .mask(LinearGradient(stops: [.init(color: .black, location: 0.9), .init(color: .clear, location: 1)],
                             startPoint: .top, endPoint: .bottom))
    }
}

private struct ProjectRow: View {
    let name: String
    let count: Int
    let on: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                ProjectBadge(name: name, size: 22)
                Text(name).font(.system(size: 12, weight: .medium)).lineLimit(1)
                Spacer(minLength: 0)
                Text("\(count)").font(.system(size: 11).monospacedDigit()).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(.primary.opacity(on ? 0.12 : 0)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(name)
    }
}

/// One earlier reply. A click plays it; pointing at it shows Play and Go to this session.
private struct PastRow: View {
    @ObservedObject var store: Store
    let past: PastReply
    let named: Bool  // with its project: the list of all replies
    @State private var hover = false

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            if named { ProjectBadge(name: past.project, size: 26) }
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    if named { Text(past.project).font(.system(size: 12, weight: .semibold)) }
                    Text(past.when).font(.system(size: 11).monospacedDigit()).foregroundStyle(.secondary)
                }
                .lineLimit(1)
                Text(past.line)
                    .font(.system(size: 12))
                    .foregroundStyle(.primary.opacity(0.8))
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
        .padding(8)
        .contentShape(Rectangle())
        .onTapGesture { play() }
        .overlay(alignment: .trailing) {
            if hover {
                HStack(spacing: 6) {
                    if let link = past.link {
                        round("arrow.up.right", "Go to this session", .primary.opacity(0.12)) { NSWorkspace.shared.open(link) }
                    }
                    if !store.muted { round("play.fill", "Play this reply", .accentColor, action: play) }
                }
                .padding(.trailing, 8)
                .padding(.leading, 20)
                .frame(maxHeight: .infinity)
                // Over the end of the text, so the text doesn't wrap again under the pointer.
                .background(LinearGradient(stops: [.init(color: .clear, location: 0), .init(color: under, location: 0.25)],
                                           startPoint: .leading, endPoint: .trailing))
            }
        }
        .background(hover ? under : .clear)
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
        .onHover { hover = $0 }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
        .accessibilityAction { play() }
    }

    @Environment(\.colorScheme) private var scheme
    private var under: Color { Color(white: scheme == .dark ? 0.13 : 0.88) }

    private func play() { if !store.muted { store.replay(past) } }

    private func round(_ symbol: String, _ help: String, _ fill: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(fill == .accentColor ? .white : .primary)
                .frame(width: 28, height: 28)
                .background(Circle().fill(fill))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .help(help)
    }
}

/// The volume slider, shown in the row in place of the title. Closes itself once left alone.
struct VolumeTrack: View {
    @ObservedObject var store: Store
    let close: () -> Void
    @State private var hover = false
    private let knob: CGFloat = 16

    /// Any change here is the slider being used, and restarts the wait before it closes.
    private struct Use: Equatable { var volume: Double, held: Bool, hover: Bool }

    var body: some View {
        HStack(spacing: 10) {
            GeometryReader { g in
                let room = max(1, g.size.width - knob)
                let x = room * (store.volume - 5) / 95
                ZStack(alignment: .leading) {
                    Capsule().fill(.primary.opacity(0.16)).frame(height: 6)
                    Capsule().fill(store.muted ? AnyShapeStyle(.secondary) : AnyShapeStyle(Color.accentColor))
                        .frame(width: x + knob / 2, height: 6)
                    Circle().fill(.white).frame(width: knob, height: knob)
                        .shadow(color: .black.opacity(0.35), radius: 2, y: 1)
                        .offset(x: x)
                }
                .frame(maxHeight: .infinity)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0)
                    .onChanged { d in
                        if !store.volumeHeld { store.volumeHeld = true }
                        store.setVolume(5 + 95 * (d.location.x - knob / 2) / room)
                    }
                    .onEnded { _ in
                        store.volumeHeld = false
                        store.volumeSettled()
                    })
            }
            Text("\(Int(store.volume))%")
                .font(.system(size: 11, weight: .medium).monospacedDigit())
                .foregroundStyle(.secondary)
                .fixedSize()
                .frame(width: 34, alignment: .trailing)
        }
        .padding(.leading, 8)
        .padding(.trailing, 6)
        .frame(height: 39)  // as tall as the title
        .onHover { hover = $0 }
        .onDisappear { store.volumeHeld = false }
        .task(id: Use(volume: store.volume, held: store.volumeHeld, hover: hover)) {
            if store.volumeHeld || hover { return }
            try? await Task.sleep(for: .seconds(2))
            if !Task.isCancelled { close() }
        }
        .accessibilityRepresentation {
            Slider(value: Binding(get: { store.volume }, set: store.setVolume), in: 5...100) { Text("Volume") }
        }
    }
}

// MARK: - Notch (Dynamic Island style)

/// Where the camera notch is. Without a notched screen (lid closed, external display only),
/// a notch-sized spot at the top centre of the main screen stands in for it.
struct NotchGeometry: Equatable {
    var screenFrame: NSRect
    var width: CGFloat
    var height: CGFloat
    var centerX: CGFloat
    var hasNotch: Bool

    static func current() -> NotchGeometry {
        if let s = NSScreen.screens.first(where: { $0.safeAreaInsets.top > 0 }),
           let l = s.auxiliaryTopLeftArea, let r = s.auxiliaryTopRightArea {
            let w = s.frame.width - l.width - r.width
            return NotchGeometry(screenFrame: s.frame, width: w, height: s.safeAreaInsets.top,
                                 centerX: s.frame.minX + l.width + w / 2, hasNotch: true)
        }
        let s = NSScreen.main ?? NSScreen.screens[0]
        return NotchGeometry(screenFrame: s.frame, width: 200, height: max(24, s.frame.maxY - s.visibleFrame.maxY),
                             centerX: s.frame.midX, hasNotch: false)
    }
}

final class NotchState: ObservableObject {
    @Published var geo = NotchGeometry.current()
    @Published var expanded = false   // clicked open
    @Published var hover = false      // pointer on the closed island while it plays
    @Published var mutedFlash = false // something tried to play while muted: show it briefly
    @Published var ready = false      // a reply finished in the last few minutes: stay as a small peek
    @Published var shakes: CGFloat = 0
    @Published var history = false    // the open island has the earlier replies under its controls
    let wing: CGFloat = 38            // width beside the notch for the badge and the bars
    let flare: CGFloat = 8            // top corners curve outward into the menu bar by this much
    var openSize: CGSize {
        CGSize(width: max(geo.width + 2 * wing, 450), height: geo.height + 66 + (history ? HistoryPanel.height : 0))
    }
    /// The window: the open island with its history, its flares, and room for the spring to overshoot.
    var maxSize: CGSize { CGSize(width: openSize.width + 2 * flare + 40, height: geo.height + 66 + HistoryPanel.height + 16) }

    /// The island's body (without flares). Nothing playing: the notch itself, drawn invisible.
    func size(speaking: Bool) -> CGSize {
        if expanded { return openSize }
        if speaking || mutedFlash || ready { return CGSize(width: geo.width + 2 * wing, height: geo.height) }
        return CGSize(width: geo.width, height: geo.height)
    }
}

/// Side-to-side shake, one cycle per unit of `animatableData`.
struct Shake: GeometryEffect {
    var animatableData: CGFloat
    func effectValue(size _: CGSize) -> ProjectionTransform {
        ProjectionTransform(CGAffineTransform(translationX: 6 * sin(animatableData * .pi * 2), y: 0))
    }
}

/// The island's outline: rounded bottom corners, and top corners that curve outward
/// into the menu bar so it reads as part of the notch. `flare` is drawn outside the body.
struct IslandShape: Shape {
    var radius: CGFloat
    var flare: CGFloat
    /// Leave out the top edge: for the border, which would otherwise draw a line along the screen's top.
    var outlineOnly = false
    var animatableData: CGFloat {
        get { radius }
        set { radius = newValue }
    }

    func path(in r: CGRect) -> Path {
        let f = flare, w = r.width, h = r.height, rad = min(radius, (w - 2 * f) / 2, h / 2)
        var p = Path()
        p.move(to: CGPoint(x: 0, y: 0))
        p.addQuadCurve(to: CGPoint(x: f, y: f), control: CGPoint(x: f, y: 0))
        p.addLine(to: CGPoint(x: f, y: h - rad))
        p.addArc(tangent1End: CGPoint(x: f, y: h), tangent2End: CGPoint(x: f + rad, y: h), radius: rad)
        p.addLine(to: CGPoint(x: w - f - rad, y: h))
        p.addArc(tangent1End: CGPoint(x: w - f, y: h), tangent2End: CGPoint(x: w - f, y: h - rad), radius: rad)
        p.addLine(to: CGPoint(x: w - f, y: f))
        p.addQuadCurve(to: CGPoint(x: w, y: 0), control: CGPoint(x: w - f, y: 0))
        if !outlineOnly { p.closeSubpath() }
        return p
    }
}

/// Left of the notch: who is talking. A reply shows its project's initial on a colour fixed
/// per project; a read-aloud request shows a book on indigo, so the two never look alike.
struct Badge: View {
    @ObservedObject var store: Store
    let size: CGFloat

    var body: some View {
        if store.isRequest {
            RoundedRectangle(cornerRadius: size * 0.27, style: .continuous)
                .fill(Color(red: 0.36, green: 0.33, blue: 0.85))
                .frame(width: size, height: size)
                .overlay { Image(systemName: "book.fill").font(.system(size: size * 0.5, weight: .semibold)) }
                .foregroundStyle(.white)
        } else {
            ProjectBadge(name: store.project ?? "?", size: size)
        }
    }
}

struct ProjectBadge: View {
    let name: String
    let size: CGFloat

    var body: some View {
        let hue = Double(name.unicodeScalars.reduce(0) { ($0 &* 31 &+ Int($1.value)) & 0xffff } % 360) / 360
        RoundedRectangle(cornerRadius: size * 0.27, style: .continuous)
            .fill(Color(hue: hue, saturation: 0.55, brightness: 0.85))
            .frame(width: size, height: size)
            .overlay {
                Text(String(name.prefix(1)).uppercased())
                    .font(.system(size: size * 0.55, weight: .bold, design: .rounded))
            }
            .foregroundStyle(.white)
    }
}

struct NotchView: View {
    @ObservedObject var store: Store
    @ObservedObject var notch: NotchState
    var onOpen: () -> Void = {}
    var onClose: () -> Void = {}

    var body: some View {
        let body = notch.size(speaking: store.speaking)
        let open = notch.expanded
        let peek = store.speaking || notch.mutedFlash || notch.ready
        let live = open || peek
        let spring = Animation.spring(duration: 0.28, bounce: 0.18)
        ZStack(alignment: .top) {
            ZStack(alignment: .top) {
                // Closed, while playing: badge left of the notch, bars right. Nothing to click.
                HStack(spacing: 0) {
                    Badge(store: store, size: 18)
                    Spacer(minLength: 0)
                    if store.muted {
                        Image(systemName: "speaker.slash.fill")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(.red)
                    } else {
                        VoiceVisual(store: store, large: false)
                    }
                }
                .padding(.horizontal, 10)
                // Its own width: the hidden controls below are wider than the closed island and
                // would push the badge and the bars out past its edges.
                .frame(width: body.width, height: notch.geo.height)
                .opacity(open || !peek ? 0 : 1)
                .environment(\.animateVoice, !open && peek)

                // Open: the full controls under the notch.
                VStack(spacing: 0) {
                    HStack(spacing: 10) {
                        Badge(store: store, size: 38)
                        ControlsRow(store: store, showHistory: $notch.history, barsAfterTitle: true)
                    }
                    .padding(.horizontal, 16)
                    .frame(height: 60, alignment: .top)
                    if notch.history {
                        HistoryPanel(store: store)
                            .frame(height: HistoryPanel.height)
                            .transition(.asymmetric(insertion: .opacity.animation(.easeOut(duration: 0.15).delay(0.12)),
                                                    removal: .opacity.animation(.easeOut(duration: 0.06))))
                    }
                }
                .padding(.top, notch.geo.height + 6)
                .opacity(open ? 1 : 0)
                .environment(\.animateVoice, open)
                .animation(open ? .easeOut(duration: 0.14).delay(0.04) : .easeOut(duration: 0.08), value: open)
            }
            .frame(width: body.width, height: body.height, alignment: .top)
            .padding(.horizontal, notch.flare)
            .background(IslandShape(radius: open ? 24 : 10, flare: notch.flare).fill(Color.black))
            // Hairline border so black doesn't vanish into dark windows behind it.
            .overlay(IslandShape(radius: open ? 24 : 10, flare: notch.flare, outlineOnly: true)
                .stroke(Color.white.opacity(0.14), lineWidth: 1))
            .contentShape(IslandShape(radius: open ? 24 : 10, flare: notch.flare))
            .onTapGesture { if !open && peek { onOpen() } }
            .scaleEffect(notch.hover && !open ? 1.07 : 1, anchor: .top)
            .modifier(Shake(animatableData: notch.shakes))
            .contextMenu { SettingsMenu() }
            // Nothing playing and not open: draw nothing, the real notch is there.
            .opacity(live ? 1 : 0)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .environment(\.colorScheme, .dark)
        .animation(spring, value: open)
        .animation(spring, value: notch.history)
        .animation(spring, value: store.speaking)
        .animation(spring, value: notch.mutedFlash)
        .animation(.spring(duration: 0.2, bounce: 0.35), value: notch.hover)
    }
}

/// Takes the first click even though the panel never becomes the active window;
/// without this the click that should open the island only focuses it.
final class FirstClickHostingView<Content: View>: NSHostingView<Content> {
    override func acceptsFirstMouse(for _: NSEvent?) -> Bool { true }
}

final class NotchPanel: NSPanel {
    init(store: Store, notch: NotchState, onOpen: @escaping () -> Void, onClose: @escaping () -> Void) {
        super.init(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        isFloatingPanel = true
        level = NSWindow.Level(rawValue: NSWindow.Level.mainMenu.rawValue + 3)  // above the menu bar
        collectionBehavior = [.canJoinAllSpaces, .stationary, .fullScreenAuxiliary, .ignoresCycle]
        backgroundColor = .clear
        isOpaque = false
        hasShadow = false
        hidesOnDeactivate = false
        isMovable = false
        let host = FirstClickHostingView(rootView: NotchView(store: store, notch: notch, onOpen: onOpen, onClose: onClose))
        host.sizingOptions = []
        contentView = host
    }
    override var canBecomeKey: Bool { true }
}

final class FloatingPanel: NSPanel {
    private let history: NSPanel
    private var historyWatch: AnyCancellable?

    /// The earlier replies, in a window of their own that moves with the pill. Not a popover: this app
    /// is never the active one, and a popover then stays open when another app is clicked.
    private static func historyPanel(_ store: Store) -> NSPanel {
        let shape = RoundedRectangle(cornerRadius: 20, style: .continuous)
        let view = HistoryPanel(store: store, line: false)
            .frame(width: 450, height: HistoryPanel.height)
            .background(.regularMaterial, in: shape)
            .overlay(shape.strokeBorder(.primary.opacity(0.08)))
        let p = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 450, height: HistoryPanel.height),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
        p.level = .floating
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        p.backgroundColor = .clear
        p.isOpaque = false
        p.hasShadow = true
        p.hidesOnDeactivate = false
        p.contentView = FirstClickHostingView(rootView: view)
        return p
    }

    private func showHistory(_ on: Bool) {
        guard on, isVisible else {
            if history.parent != nil { removeChildWindow(history) }
            return history.orderOut(nil)
        }
        // Under the pill, right edges in line; above it when there is no room below.
        let size = history.frame.size, room = (screen ?? NSScreen.main)?.visibleFrame ?? frame
        let below = frame.minY - size.height + 4
        history.setFrameOrigin(NSPoint(x: min(max(frame.maxX - 10 - size.width, room.minX + 8), room.maxX - size.width - 8),
                                       y: below > room.minY ? below : frame.maxY - 4))
        addChildWindow(history, ordered: .above)
    }

    init(store: Store) {
        history = Self.historyPanel(store)
        super.init(contentRect: NSRect(x: 0, y: 0, width: 320, height: 73),
                   styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        isFloatingPanel = true
        level = .floating
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        backgroundColor = .clear
        isOpaque = false
        hasShadow = true
        hidesOnDeactivate = false
        let host = FirstClickHostingView(rootView: Panel(store: store))
        host.sizingOptions = [.intrinsicContentSize]
        contentView = host
        // The window must be as big as the pill: in a smaller one its buttons miss clicks. A frame
        // saved by an older version is smaller, so only its place is kept.
        let size = host.fittingSize
        setContentSize(size)
        if setFrameUsingName("ClaudeVoicePanel") {
            setContentSize(size)
        } else if let screen = NSScreen.main {
            let f = screen.visibleFrame
            setFrameOrigin(NSPoint(x: f.maxX - frame.width - 16, y: f.maxY - frame.height - 16))
        }
        setFrameAutosaveName("ClaudeVoicePanel")
        historyWatch = store.$pillHistory.removeDuplicates().dropFirst().sink { [weak self] in self?.showHistory($0) }
        // Last, because naming the frame moves the window to the saved place again. The pill may be
        // wider than when that was saved: keep it on the screen.
        if let f = (screen ?? NSScreen.main)?.visibleFrame, frame.maxX > f.maxX {
            setFrameOrigin(NSPoint(x: f.maxX - frame.width, y: frame.minY))
        }
    }
    override var canBecomeKey: Bool { true }
}

// MARK: - App

final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let store = Store()
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    var panel: FloatingPanel!
    let notch = NotchState()
    var notchPanel: NotchPanel!
    let menu = NSMenu()
    var showPanel: Bool {
        get { UserDefaults.standard.object(forKey: "showPanel") as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: "showPanel") }
    }
    /// The notch island (experimental) runs alongside the pill; each is switched on its own.
    var showNotch: Bool {
        get { UserDefaults.standard.object(forKey: "showNotch") as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: "showNotch") }
    }
    var menuOpen = false
    var lastInside = Date.distantPast
    var seenMutedAttempt = 0.0
    var flashUntil = Date.distantPast
    var readyUntil = Date.distantPast
    var wasSpeaking = false
    /// How long the island stays as a small peek after a reply ends, so Replay and Go to stay close.
    let readyFor: TimeInterval = 5 * 60

    func applicationDidFinishLaunching(_: Notification) {
        panel = FloatingPanel(store: store)
        notchPanel = NotchPanel(store: store, notch: notch,
                                onOpen: { [weak self] in self?.setOpen(true) },
                                onClose: { [weak self] in self?.setOpen(false) })
        // A click anywhere outside the island closes it. Mouse monitors need no permission.
        NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] _ in
            if self?.store.pillHistory == true { self?.store.pillHistory = false }
            // While something plays the island stays open; otherwise a click elsewhere folds it.
            if self?.notch.expanded == true && self?.store.speaking == false { self?.setOpen(false) }
        }
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        store.reload()
        seenMutedAttempt = store.mutedAttempt  // don't flash for one that happened before launch
        refreshIcon()
        watchFiles()
        showControls()
        let nc = NotificationCenter.default
        nc.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { [weak self] _ in
            self?.notch.geo = .current()
            self?.placeNotchWindow()
        }
        // Keep the notch open while its voice menu is showing.
        nc.addObserver(forName: NSMenu.didBeginTrackingNotification, object: nil, queue: .main) { [weak self] _ in self?.menuOpen = true }
        nc.addObserver(forName: NSMenu.didEndTrackingNotification, object: nil, queue: .main) { [weak self] _ in self?.menuOpen = false }
    }

    func showControls() {
        if showPanel {
            panel.orderFrontRegardless()
        } else {
            store.pillHistory = false
            panel.orderOut(nil)
        }
        if showNotch {
            placeNotchWindow()
            notchPanel.orderFrontRegardless()
        } else {
            notchPanel.orderOut(nil)
        }
        tickNotch()
    }

    private var folderWatch: DispatchSourceFileSystemObject?

    /// The hook and the terminal also change these files. The hook replaces them, which the folder
    /// reports at once. A slow check covers what it doesn't report: a file rewritten in place, and
    /// the end of the island's peek.
    func watchFiles() {
        let fd = open(home, O_EVTONLY)
        if fd >= 0 {
            let watch = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: .write, queue: .main)
            watch.setEventHandler { [weak self] in self?.refresh() }
            watch.setCancelHandler { close(fd) }
            watch.resume()
            folderWatch = watch
        }
        let t = Timer.scheduledTimer(withTimeInterval: fd >= 0 ? 2 : 0.5, repeats: true) { [weak self] _ in self?.refresh() }
        t.tolerance = 0.2
    }

    func refresh() {
        store.reload()
        refreshIcon()
        tickNotch()
    }

    /// The notch window never changes size: it is as big as the open island plus room for the
    /// spring's overshoot, and only the black shape inside it animates. Clicks pass through it
    /// while the island is closed, so the menu bar and windows under it keep working.
    func placeNotchWindow() {
        let g = notch.geo
        let w = notch.maxSize.width, h = notch.maxSize.height
        notchPanel.setFrame(NSRect(x: g.centerX - w / 2, y: g.screenFrame.maxY - h, width: w, height: h), display: true)
        notchPanel.ignoresMouseEvents = true
    }

    /// Haptic only when the user did it (click); opening and folding on their own stays silent.
    func setOpen(_ open: Bool, haptic: Bool = true) {
        guard open != notch.expanded else { return }
        notch.expanded = open
        if !open { notch.history = false }
        notch.hover = false
        if haptic { playHaptic() }
        followPointer()
    }

    private var hoverTimer: Timer?
    private var pointerMonitors: [Any] = []

    /// Follow the pointer only while there is an island for it to touch; idle, nothing runs.
    /// Hover is read from the pointer position: the notch window changes size under the
    /// pointer, which tracking areas miss. Needs no permission.
    func followPointer() {
        let shown = notchPanel.isVisible
        let busy = shown && (store.speaking || notch.expanded || notch.mutedFlash || notch.hover)
        if busy && hoverTimer == nil {
            hoverTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 20, repeats: true) { [weak self] _ in self?.tickNotch() }
        } else if !busy, let t = hoverTimer {
            t.invalidate()
            hoverTimer = nil
        }
        // Pointer moves update hover and click-through at once, so the first click on the island lands.
        let touchable = busy || (shown && notch.ready)
        if touchable && pointerMonitors.isEmpty {
            pointerMonitors = [
                NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved]) { [weak self] _ in self?.pointerMoved() },
                NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved]) { [weak self] e in self?.pointerMoved(); return e },
            ].compactMap { $0 }
        } else if !touchable && !pointerMonitors.isEmpty {
            pointerMonitors.forEach(NSEvent.removeMonitor)
            pointerMonitors = []
        }
    }

    private var pointerWasNear = false
    func pointerMoved() {
        let near = notchPanel.frame.insetBy(dx: -40, dy: -40).contains(NSEvent.mouseLocation)
        if near || pointerWasNear { tickNotch() }  // one more tick on the way out, to clear hover
        pointerWasNear = near
    }

    func tickNotch() {
        defer { followPointer() }
        guard notchPanel.isVisible else { return }
        // Something tried to play while muted: show it for a few seconds and shake, with a buzz.
        if store.mutedAttempt > seenMutedAttempt {
            seenMutedAttempt = store.mutedAttempt
            flashUntil = Date().addingTimeInterval(4)
            notch.mutedFlash = true
            withAnimation(.linear(duration: 0.5).delay(0.35)) { notch.shakes += 3 }
            for i in 0..<3 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35 + Double(i) * 0.16) { [weak self] in self?.playHaptic() }
            }
        }
        if notch.mutedFlash && Date() > flashUntil && !notch.hover && !notch.expanded {
            notch.mutedFlash = false
        }
        // Playing: always fully open. Finished: fold to a small peek for a few minutes, then go.
        if store.speaking && !wasSpeaking { setOpen(true, haptic: false) }
        if !store.speaking && wasSpeaking {
            readyUntil = Date().addingTimeInterval(readyFor)
            let pointerOn = notchPanel.frame.contains(NSEvent.mouseLocation) && Date().timeIntervalSince(lastInside) < 0.4
            if !pointerOn && !menuOpen && !store.volumeHeld { setOpen(false, haptic: false) }
        }
        wasSpeaking = store.speaking
        let ready = !store.speaking && Date() < readyUntil
        if ready != notch.ready { notch.ready = ready }
        let peek = store.speaking || notch.mutedFlash || ready

        let g = notch.geo
        let size = notch.size(speaking: store.speaking)
        let w = size.width + 2 * notch.flare
        let island = NSRect(x: g.centerX - w / 2, y: g.screenFrame.maxY - size.height, width: w, height: size.height)
        let inside = island.insetBy(dx: 0, dy: -2).contains(NSEvent.mouseLocation)
        if inside { lastInside = Date() }

        // Closed and playing: the pointer on it makes it grow a little, with a tap.
        let hover = peek && !notch.expanded && inside
        if hover != notch.hover {
            notch.hover = hover
            if hover { playHaptic() }
        }
        // Open: folds back once nothing plays and the pointer has left (and no menu is showing).
        if notch.expanded && !peek && !menuOpen && !store.volumeHeld && Date().timeIntervalSince(lastInside) > 0.4 {
            setOpen(false, haptic: false)
        }
        // The window takes clicks only with the pointer on the island itself; everywhere else,
        // including the clear margin around it, clicks go to the windows underneath (and a click
        // there folds the open island via the global monitor, unless something is playing).
        let takeClicks = store.volumeHeld || (inside && (peek || notch.expanded))
        if notchPanel.ignoresMouseEvents == takeClicks { notchPanel.ignoresMouseEvents = !takeClicks }
    }

    /// The three patterns macOS offers. They are felt only with a finger on a Force Touch trackpad.
    static let haptics: [(String, NSHapticFeedbackManager.FeedbackPattern?)] =
        [("None", nil), ("Generic", .generic), ("Alignment", .alignment), ("Level change", .levelChange)]
    var hapticIndex: Int {
        get { UserDefaults.standard.object(forKey: "haptic") as? Int ?? 2 }
        set { UserDefaults.standard.set(newValue, forKey: "haptic") }
    }
    func playHaptic() {
        guard let p = App.haptics[min(hapticIndex, App.haptics.count - 1)].1 else { return }
        NSHapticFeedbackManager.defaultPerformer.perform(p, performanceTime: .now)
    }

    private var shownSymbol = ""
    func refreshIcon() {
        let symbol = store.statusSymbol
        if symbol == shownSymbol { return }  // setting the image redraws the menu bar even when it is the same
        shownSymbol = symbol
        let image = NSImage(systemSymbolName: symbol, accessibilityDescription: store.muted ? "Replies muted" : "Replies spoken")
        image?.isTemplate = true
        item.button?.image = image
    }

    // Rebuilt each time it opens, so titles and checkmarks are current.
    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        let jump = add(store.project.map { "Go to \($0) (last reply)" } ?? "Go to last reply", #selector(goTo), "g")
        jump.isEnabled = store.link != nil
        menu.addItem(.separator())
        add(store.muted ? "Unmute Claude replies" : "Mute Claude replies", #selector(flip), "m")
        add("Stop current reply", #selector(stop), "s").isEnabled = store.speaking
        add("Replay last reply", #selector(replay), "r").isEnabled = store.hasLast && !store.muted

        let historyItem = NSMenuItem(title: "History", action: nil, keyEquivalent: "")
        let past = NSMenu()
        for reply in store.history {
            let pi = NSMenuItem(title: reply.label, action: #selector(replayPast(_:)), keyEquivalent: "")
            pi.target = self
            pi.representedObject = reply
            past.addItem(pi)
        }
        historyItem.submenu = past
        historyItem.isEnabled = !store.history.isEmpty && !store.muted
        menu.addItem(historyItem)

        let volumeItem = NSMenuItem()
        volumeItem.view = volumeRow()
        menu.addItem(volumeItem)

        let voiceItem = NSMenuItem(title: "Voice", action: nil, keyEquivalent: "")
        let sub = NSMenu()
        for (i, v) in voices.enumerated() {
            let vi = NSMenuItem(title: v.label, action: #selector(pickVoice(_:)), keyEquivalent: "")
            vi.target = self
            vi.tag = i
            vi.state = v.id == store.voiceID ? .on : .off
            sub.addItem(vi)
        }
        voiceItem.submenu = sub
        menu.addItem(voiceItem)

        menu.addItem(.separator())
        add(showPanel ? "Hide floating pill" : "Show floating pill", #selector(togglePanel), "f")
        add(showNotch ? "Hide notch island (experimental)" : "Show notch island (experimental)", #selector(toggleNotch), "n")
        let hapticItem = NSMenuItem(title: "Island haptic", action: nil, keyEquivalent: "")
        let hsub = NSMenu()
        for (i, h) in App.haptics.enumerated() {
            let hi = NSMenuItem(title: h.0, action: #selector(pickHaptic(_:)), keyEquivalent: "")
            hi.target = self
            hi.tag = i
            hi.state = i == hapticIndex ? .on : .off
            hsub.addItem(hi)
        }
        hapticItem.submenu = hsub
        menu.addItem(hapticItem)
        menu.addItem(.separator())
        if Setup.packaged { add("Uninstall Claude Voice…", #selector(uninstall), "") }
        menu.addItem(NSMenuItem(title: "Quit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
    }

    /// A slider row in the menu, like the system's Sound menu.
    func volumeRow() -> NSView {
        let row = NSView(frame: NSRect(x: 0, y: 0, width: 240, height: 30))
        let low = NSImageView(image: NSImage(systemSymbolName: "speaker.fill", accessibilityDescription: nil)!)
        let high = NSImageView(image: NSImage(systemSymbolName: "speaker.wave.3.fill", accessibilityDescription: "Volume")!)
        for v in [low, high] { v.contentTintColor = .secondaryLabelColor }
        low.frame = NSRect(x: 14, y: 8, width: 14, height: 14)
        high.frame = NSRect(x: 210, y: 8, width: 18, height: 14)
        let slider = NSSlider(value: store.volume, minValue: 5, maxValue: 100, target: self, action: #selector(slideVolume(_:)))
        slider.frame = NSRect(x: 32, y: 5, width: 174, height: 20)
        slider.isContinuous = true
        slider.controlSize = .small
        [low, slider, high].forEach(row.addSubview)
        return row
    }

    @objc func slideVolume(_ sender: NSSlider) {
        store.setVolume(sender.doubleValue)
        refreshIcon()
        if NSApp.currentEvent?.type == .leftMouseUp { store.volumeSettled() }
    }

    @discardableResult
    func add(_ title: String, _ action: Selector, _ key: String) -> NSMenuItem {
        let mi = NSMenuItem(title: title, action: action, keyEquivalent: key)
        mi.target = self
        menu.addItem(mi)
        return mi
    }

    @objc func uninstall() { Setup.uninstall() }
    @objc func goTo() { store.goToOrigin() }
    @objc func flip() { store.setMuted(!store.muted); refreshIcon() }
    @objc func stop() { store.stop() }
    @objc func replay() { store.replay() }
    @objc func replayPast(_ sender: NSMenuItem) {
        if let past = sender.representedObject as? PastReply { store.replay(past) }
    }
    @objc func pickVoice(_ sender: NSMenuItem) { store.setVoice(voices[sender.tag]) }
    @objc func togglePanel() {
        showPanel.toggle()
        showControls()
    }
    @objc func pickHaptic(_ sender: NSMenuItem) {
        hapticIndex = sender.tag
        playHaptic()  // the finger is on the trackpad from the click, so this one is felt
    }
    @objc func toggleNotch() {
        showNotch.toggle()
        showControls()
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
