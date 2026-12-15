import AppKit
import CryptoKit
import MetalKit
import simd

typealias V = SIMD3<Float>
typealias Q = SIMD4<Float>
struct Section: Decodable {
  let n: Int
  let low, high: V
  func visible(_ eye: V, _ side: V, _ up: V, _ front: V) -> Bool {
    let delta = (low + high) * 0.5 - eye
    let extent = (high - low) * 0.5
    func inside(_ normal: V) -> Bool {
      return dot(delta, normal) + dot(extent, abs(normal)) >= -0.001
    }
    return inside(front) && inside(front + side) && inside(front - side) && inside(front + up)
      && inside(front - up)
  }
}
struct Record: Decodable {
  let number, blocks, added, removed, changed, triangles: Int
  let run, sha256_scene, artifact_sha256, mesh_sha256, sections_sha256: String
  let published: Double
  let focus: V?
}
struct Index: Decodable { let versions: [Record] }
struct Package: Decodable {
  let history: String?
  let groups: [Section]
  let mesh, digest, scene, artifact, fingerprint: String
  let blocks: Int
  let inside: [Float]
  func checkedData() throws -> Data {
    for (file, expected) in [(scene, artifact), (mesh, digest)] {
      let data = try Data(contentsOf: URL(fileURLWithPath: file))
      guard SHA256.hash(data: data).map({ String(format: "%02x", $0) }).joined() == expected
      else { throw Failure.changed }
      if file == mesh { return data }
    }
    throw Failure.changed
  }
}
enum Failure: LocalizedError {
  case changed
  var errorDescription: String? { "场景或本机缓存已改变。请重新校验并生成观察器。" }
}
struct Pose {
  var p: V
  var yaw, pitch, fov: Float
  init(_ a: [Float]) {
    p = V(a[0], a[1], a[2])
    yaw = a[3]
    pitch = a[4]
    fov = a[5]
  }
  var radians: Float { yaw * .pi / 180 }
  var forward: V {
    let b = pitch * .pi / 180
    return V(sin(radians) * cos(b), sin(b), -cos(radians) * cos(b))
  }
  var right: V { V(cos(radians), 0, sin(radians)) }
  func uniform(_ aspect: Float) -> (Q, Q, Q, Q) {
    let k: Float = 1 / tan(fov * .pi / 360)
    return (Q(p, 1), Q(right * (k / aspect), 0), Q(cross(right, forward) * k, 0), Q(forward, 0))
  }
}
final class IslandView: MTKView, MTKViewDelegate, NSWindowDelegate {
  var queue: MTLCommandQueue!
  var wire, light, glass, world, sky: MTLRenderPipelineState!
  var overlayDepth, glassDepth, depth: MTLDepthStencilState!
  var verts, idx: MTLBuffer!
  var tex, shadowMap: MTLTexture!
  var count = 0
  let slots = DispatchSemaphore(value: 2)
  var keys = Set<UInt16>()
  var poses = [
    Pose([36, 80, 75, -24, -19, 67]), Pose([7, 62, 30, 0, 17, 72]),
    Pose([7.5, 59.4, 10.5, 0, 13, 78]), Pose([14.5, 65.62, 3.5, 276.34, -22.116, 70]),
    Pose([-0.5, 62.62, 4.5, 18.435, -50.134, 69]),
  ]
  var camera = Pose([36, 80, 75, -24, -19, 67])
  var last = CACurrentMediaTime()
  var dirty = true
  var prevDrawable = CGSize.zero
  var frameID = 0
  var dropped = 0
  var presented = [Int: Double]()
  var gpu = [Int: Double]()
  var benchmark: String?
  var loaded: Package!
  var rendered = [Int: Int]()
  var hudChecks = [String: String]()
  var drag = false
  var highlight = false
  var lines: MTLBuffer?
  var marks = 0
  var request = 0
  static func points(_ file: URL, _ version: Record) throws -> [Q] {
    let raw = try Data(contentsOf: file)
    guard let rows = try JSONSerialization.jsonObject(with: raw) as? [[Any]],
      rows.count == version.added + version.removed + version.changed
    else { throw Failure.changed }
    var groups = [[Q](), [Q](), [Q]()]
    for r in rows {
      guard r.count == 5, let x = r[0] as? Int, let y = r[1] as? Int, let z = r[2] as? Int,
        let a = r[3] as? String, let b = r[4] as? String
      else { throw Failure.changed }
      let k = b == "minecraft:air" ? 0 : a == "minecraft:air" ? 1 : 2
      groups[k].append(Q(Float(x), Float(y), Float(z), [-1, 1, 0][k]))
    }
    guard groups.map({ $0.count }) == [version.removed, version.added, version.changed] else {
      throw Failure.changed
    }
    return groups.flatMap { $0 }
  }
  func refreshHighlight() {
    request += 1
    lines = nil
    marks = 0
    dirty = true
    guard highlight, current > 0, let root = root else { return }
    let item = records[current - 1]
    let serial = request
    let d = device!
    loader.async {
      do {
        let pts = try IslandView.points(root.appendingPathComponent(item.run + "/diff.json"), item)
        let buffer =
          pts.isEmpty
          ? nil : d.makeBuffer(bytes: pts, length: pts.count * 16, options: .storageModeShared)
        DispatchQueue.main.async {
          guard self.request == serial else { return }
          self.lines = buffer
          self.marks = pts.count
          self.dirty = true
        }
      } catch {
        DispatchQueue.main.async {
          self.note = "差异未加载"
          self.dirty = true
        }
      }
    }
  }
  var records: [Record] = []
  var following = true, loading = false
  var selected = 0, current = 0
  var previousIndex = Data()
  var note = ""
  var root: URL?
  var logPath: String?
  let loader = DispatchQueue(label: "local.build-everything.versions", qos: .userInitiated)
  func begin(_ package: Package) {
    guard let location = package.history else { return }
    root = URL(fileURLWithPath: location)
    if let i = CommandLine.arguments.firstIndex(of: "--log") {
      logPath = CommandLine.arguments[i + 1]
    }
    poll()
    Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in self?.poll() }
  }
  func poll() {
    guard let root = root else { return }
    loader.async {
      guard let bytes = try? Data(contentsOf: root.appendingPathComponent("history.json")) else {
        return
      }
      DispatchQueue.main.async {
        guard bytes != self.previousIndex,
          let index = try? JSONDecoder().decode(Index.self, from: bytes),
          !index.versions.isEmpty, index.versions.count >= self.records.count,
          index.versions.enumerated().allSatisfy({ i, v in
            v.number == i + 1
              && v.run.range(of: "^run-[A-Za-z0-9_-]+$", options: .regularExpression) != nil
          })
        else { return }
        self.previousIndex = bytes
        self.records = index.versions
        self.pick(self.following ? self.records.count : self.selected, follow: self.following)
      }
    }
  }
  func pick(_ number: Int, follow: Bool) {
    guard !records.isEmpty, let root = root else { return }
    following = follow
    selected = min(max(number, 1), records.count)
    dirty = true
    if loading { return }
    let v = records[selected - 1]
    if loaded.artifact == v.artifact_sha256 && loaded.digest == v.mesh_sha256 {
      current = selected
      note = ""
      record()
      return
    }
    let directory = root.appendingPathComponent(v.run)
    let d = device!
    loading = true
    let inside = poses[2]
    loader.async {
      do {
        let table = try Data(contentsOf: directory.appendingPathComponent("sections.json"))
        guard
          SHA256.hash(data: table).map({ String(format: "%02x", $0) }).joined() == v.sections_sha256
        else { throw Failure.changed }
        let groups = try JSONDecoder().decode([Section].self, from: table)
        let package = Package(
          history: root.path, groups: groups,
          mesh: directory.appendingPathComponent("mesh.bin").path, digest: v.mesh_sha256,
          scene: directory.appendingPathComponent("scene.litematic").path,
          artifact: v.artifact_sha256, fingerprint: v.sha256_scene,
          blocks: v.blocks,
          inside: [inside.p.x, inside.p.y, inside.p.z, inside.yaw, inside.pitch, inside.fov])
        let data = try package.checkedData()
        let buffers = try IslandView.upload(d, data, groups)
        DispatchQueue.main.async {
          self.loading = false
          if v.number != self.selected {
            self.pick(self.selected, follow: self.following)
            return
          }
          self.loaded = package
          self.install(buffers)
          self.note = ""
          self.current = v.number
          self.dirty = true
          self.record()
        }
      } catch {
        DispatchQueue.main.async {
          self.loading = false
          self.note = "校验失败，保留上版"
          self.dirty = true
          self.previousIndex = Data()
        }
      }
    }
  }
  func record() {
    refreshHighlight()
    guard let path = logPath, current > 0 else { return }
    let line =
      "\(Date().timeIntervalSince1970) v\(current)/\(records.count) follow=\(following) blocks=\(loaded.blocks) xyz=\(camera.p) yaw=\(camera.yaw) pitch=\(camera.pitch)\n"
    loader.async {
      guard let f = FileHandle(forWritingAtPath: path) else { return }
      f.seekToEndOfFile()
      f.write(Data(line.utf8))
      try? f.close()
    }
  }
  let hud = NSTextField(labelWithString: "")
  var hudTime: Double = 0
  func installHUD() {
    hud.font = .monospacedSystemFont(ofSize: 12, weight: .medium)
    hud.textColor = .white
    hud.drawsBackground = true
    hud.backgroundColor = NSColor.black.withAlphaComponent(0.68)
    hud.isSelectable = false
    hud.maximumNumberOfLines = 3
    hud.lineBreakMode = .byClipping
    hud.translatesAutoresizingMaskIntoConstraints = false
    addSubview(hud)
    hud.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 12).isActive = true
    hud.topAnchor.constraint(equalTo: topAnchor, constant: 12).isActive = true
  }
  func showHUD(_ now: Double) {
    if now - hudTime < 0.075 && (!keys.isEmpty || benchmark != nil || drag) { return }
    hudTime = now
    hud.stringValue = String(
      format: "  相机坐标  X %.2f  Y %.2f  Z %.2f  ·  yaw %.1f°  pitch %.1f°  FOV %.0f°  ",
      camera.p.x, camera.p.y, camera.p.z, camera.yaw.truncatingRemainder(dividingBy: 360),
      camera.pitch, camera.fov)
    if current > 0 {
      let v = records[current - 1]
      let mode = loading ? "载入中" : following ? "跟随" : "回看"
      hud.stringValue +=
        "\n  v\(current) / 最新 v\(records.count)  ·  \(mode)  ·  \(loaded.blocks) 格    +\(v.added)  −\(v.removed)  改 \(v.changed)   [ ] 翻页  L 最新  F 定位  H 高亮  \(note)  "
      if highlight {
        hud.stringValue +=
          "\n  v\(max(1,current-1)) → v\(current)   🟢 +\(v.added) 新增   🔴 −\(v.removed) 删除   🟡 ~\(v.changed) 替换   H 关闭  "
      }
    }
  }
  override var acceptsFirstResponder: Bool { true }
  override func keyDown(with e: NSEvent) {
    if e.modifierFlags.contains(.command) && e.keyCode == 12 {
      NSApp.terminate(nil)
      return
    }
    switch e.keyCode {
    case 4:
      if !e.isARepeat {
        highlight.toggle()
        refreshHighlight()
      }
    case 22: camera = Pose([-9.5, 50.5, -7.5, 315, 10, 88])
    case 33: pick(selected - 1, follow: false)
    case 30: pick(selected + 1, follow: false)
    case 37: pick(records.count, follow: true)
    case 3:
      if current > 0, let focus = records[current - 1].focus {
        camera.p = focus - camera.forward * 6
      }
    case 18: camera = poses[0]
    case 19: camera = poses[1]
    case 20: camera = poses[2]
    case 21: camera = poses[3]
    case 23: camera = poses[4]
    case 53:
      keys.removeAll()
      drag = false
    default: keys.insert(e.keyCode)
    }
    dirty = true
  }
  override func keyUp(with e: NSEvent) {
    keys.remove(e.keyCode)
    dirty = true
  }
  func windowDidChangeScreen(_ notification: Notification) {
    preferredFramesPerSecond = window?.screen?.maximumFramesPerSecond ?? 60
    dirty = true
  }
  func windowDidResignKey(_ notification: Notification) {
    keys.removeAll()
    drag = false
  }
  override func mouseDown(with e: NSEvent) { drag = true }
  override func mouseUp(with e: NSEvent) {
    drag = false
    dirty = true
  }
  override func mouseDragged(with e: NSEvent) {
    if drag {
      camera.yaw += Float(e.deltaX) * 0.26
      camera.pitch = max(-89.9, min(89.9, camera.pitch - Float(e.deltaY) * 0.26))
      dirty = true
    }
  }
  override func scrollWheel(with e: NSEvent) {
    camera.fov = max(20, min(112, camera.fov - Float(e.scrollingDeltaY) * 0.35))
    dirty = true
  }
  func step(_ t: Float) {
    func d(_ a: UInt16, _ b: UInt16) -> Float {
      (keys.contains(a) ? 1 : 0) - (keys.contains(b) ? 1 : 0)
    }
    camera.yaw += d(124, 123) * t * 95
    camera.pitch = min(89.9, max(-89.9, camera.pitch + d(126, 125) * t * 85))
    let v = camera.forward * d(13, 1) + camera.right * d(2, 0) + V(0, d(14, 12), 0)
    camera.p += v * (t * (NSEvent.modifierFlags.contains(.shift) ? 24 : 6) / max(1, length(v)))
  }
  func prepare(_ package: Package, _ data: Data) throws {
    loaded = package
    poses[2] = Pose(package.inside)
    let d = device!
    queue = d.makeCommandQueue()
    let lib = try d.makeLibrary(
      source: String(
        contentsOf: Bundle.main.url(forResource: "island", withExtension: "metal")!, encoding: .utf8
      ), options: nil)
    func pipeline(_ vert: String, _ frag: String, _ light: Bool = false) throws
      -> MTLRenderPipelineState
    {
      let p = MTLRenderPipelineDescriptor()
      p.vertexFunction = lib.makeFunction(name: vert)
      p.fragmentFunction = lib.makeFunction(name: frag)
      if !light { p.colorAttachments[0].pixelFormat = colorPixelFormat }
      if frag == "worldFrag" { p.isAlphaToCoverageEnabled = true }
      if frag == "glassFrag" || frag == "outlineFrag" {
        let attachment = p.colorAttachments[0]!
        attachment.isBlendingEnabled = true
        attachment.sourceRGBBlendFactor = .sourceAlpha
        attachment.destinationRGBBlendFactor = .oneMinusSourceAlpha
      }
      p.depthAttachmentPixelFormat = .depth32Float
      p.rasterSampleCount = light ? 1 : sampleCount
      return try d.makeRenderPipelineState(descriptor: p)
    }
    world = try pipeline("worldVert", "worldFrag")
    wire = try pipeline("outlineVert", "outlineFrag")
    glass = try pipeline("worldVert", "glassFrag")
    sky = try pipeline("skyVert", "skyFrag")
    light = try pipeline("shadowVert", "shadowCut", true)
    let ds = MTLDepthStencilDescriptor()
    ds.depthCompareFunction = .less
    ds.isDepthWriteEnabled = true
    depth = d.makeDepthStencilState(descriptor: ds)
    ds.isDepthWriteEnabled = false
    glassDepth = d.makeDepthStencilState(descriptor: ds)
    ds.depthCompareFunction = .always
    overlayDepth = d.makeDepthStencilState(descriptor: ds)
    try install(Self.upload(d, data, package.groups))
    delegate = self
  }
  typealias Buffers = (MTLBuffer, MTLBuffer, MTLTexture, Int)
  static func upload(_ d: MTLDevice, _ data: Data, _ groups: [Section]) throws -> Buffers {
    return try data.withUnsafeBytes { (b: UnsafeRawBufferPointer) -> Buffers in
      guard b.count >= 24 else { throw Failure.changed }
      func n(_ i: Int) -> Int { Int(b.loadUnaligned(fromByteOffset: 4 * i, as: UInt32.self)) }
      let vb = 44 * n(0)
      let ib = 12 * n(1)
      let w = n(2)
      let h = n(3)
      guard n(5) == 0, 24 + vb + ib + w * h * 4 == data.count else { throw Failure.changed }
      let count = n(1) * 3
      guard groups.reduce(0, { $0 + $1.n }) == count,
        groups.allSatisfy({ $0.n > 0 && $0.n % 3 == 0 })
      else { throw Failure.changed }
      let base = b.baseAddress! + 24
      let verts = d.makeBuffer(bytes: base, length: max(1, vb), options: .storageModeShared)!
      let idx = d.makeBuffer(bytes: base + vb, length: max(1, ib), options: .storageModeShared)!
      let desc = MTLTextureDescriptor.texture2DDescriptor(
        pixelFormat: .rgba8Unorm, width: max(w, 1), height: max(h, 1), mipmapped: false)
      desc.usage = .shaderRead
      let tex = d.makeTexture(descriptor: desc)!
      if count > 0 {
        tex.replace(
          region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0, withBytes: base + vb + ib,
          bytesPerRow: 4 * w)
      }
      return (verts, idx, tex, count)
    }
  }
  func install(_ buffers: Buffers) {
    (verts, idx, tex, count) = buffers
    let d = device!
    let sd = MTLTextureDescriptor.texture2DDescriptor(
      pixelFormat: .depth32Float, width: 4096, height: 4096, mipmapped: false)
    sd.storageMode = .private
    sd.usage = [.renderTarget, .shaderRead]
    shadowMap = d.makeTexture(descriptor: sd)
    let pass = MTLRenderPassDescriptor()
    pass.depthAttachment.texture = shadowMap
    pass.depthAttachment.loadAction = .clear
    pass.depthAttachment.storeAction = .store
    pass.depthAttachment.clearDepth = 1
    let cmd = queue.makeCommandBuffer()!
    let enc = cmd.makeRenderCommandEncoder(descriptor: pass)!
    encode(enc, light)
    enc.endEncoding()
    cmd.commit()
  }
  func encode(_ e: MTLRenderCommandEncoder, _ p: MTLRenderPipelineState) {
    e.setRenderPipelineState(p)
    if count == 0 { return }
    e.setDepthStencilState(p === glass ? glassDepth : depth)
    e.setVertexBuffer(verts, offset: 0, index: 0)
    e.setFragmentTexture(tex, index: 0)
    if p === light {
      e.drawIndexedPrimitives(
        type: .triangle, indexCount: count, indexType: .uint32, indexBuffer: idx,
        indexBufferOffset: 0)
      return
    }
    let zoom: Float = 1 / tan(camera.fov * .pi / 360)
    let side = camera.right * (zoom * Float(drawableSize.height / drawableSize.width))
    let up = cross(camera.right, camera.forward) * zoom
    let front = camera.forward
    var offset = 0
    var run = 0
    var drawn = 0
    func flush() {
      if run > 0 {
        e.drawIndexedPrimitives(
          type: .triangle, indexCount: run, indexType: .uint32, indexBuffer: idx,
          indexBufferOffset: 4 * (offset - run))
        drawn += run
        run = 0
      }
    }
    for group in loaded.groups {
      if group.visible(camera.p, side, up, front) { run += group.n } else { flush() }
      offset += group.n
    }
    flush()
    if benchmark != nil {
      rendered[frameID] = drawn / 3
      if frameID % 60 == 0 { hudChecks[String(frameID)] = hud.stringValue }
    }
  }
  func mtkView(_ v: MTKView, drawableSizeWillChange size: CGSize) { dirty = true }
  func draw(in v: MTKView) {
    let now = CACurrentMediaTime()
    let dt = Float(min(0.05, now - last))
    last = now
    if benchmark == nil && keys.isEmpty && !dirty && prevDrawable == drawableSize { return }
    if !keys.isEmpty { step(dt) }
    if benchmark != nil {
      if frameID >= 510 { return }
      let t = Float(max(0, frameID - 30) % 120) / 119
      switch max(0, frameID - 30) / 120 {
      case 0:
        camera = poses[0]
        camera.yaw += sin(6.283 * t) * 32
      case 1:
        camera = poses[1]
        camera.yaw += sin(6.283 * t) * 43
      case 2: camera = Pose([11.5, 61.65, 22 - 15 * t, 0, 5, 80])
      default:
        camera = poses[2]
        camera.yaw += t * 360
      }
    }
    showHUD(now)
    guard slots.wait(timeout: .now()) == .success else {
      dropped += 1
      return
    }
    guard let pass = currentRenderPassDescriptor, let surface = currentDrawable,
      let cmd = queue.makeCommandBuffer(), let e = cmd.makeRenderCommandEncoder(descriptor: pass)
    else {
      slots.signal()
      return
    }
    dirty = false
    prevDrawable = drawableSize
    drawScene(e)
    e.endEncoding()
    let number = frameID
    frameID += 1
    if benchmark != nil {
      surface.addPresentedHandler { [weak self] dr in
        let t = dr.presentedTime
        DispatchQueue.main.async { self?.presented[number] = t }
      }
      cmd.addCompletedHandler { [weak self] cb in
        let elapsed = 1000 * (cb.gpuEndTime - cb.gpuStartTime)
        DispatchQueue.main.async { self?.gpu[number] = elapsed }
      }
      if frameID == 510 {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.report() }
      }
    }
    let signal = slots
    cmd.addCompletedHandler { _ in signal.signal() }
    cmd.present(surface)
    cmd.commit()
  }
  func drawScene(_ e: MTLRenderCommandEncoder) {
    var h = Float(drawableSize.height)
    e.setRenderPipelineState(sky)
    e.setFragmentBytes(&h, length: 4, index: 0)
    e.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
    var u = camera.uniform(Float(drawableSize.width) / h)
    e.setVertexBytes(&u, length: 64, index: 1)
    e.setFragmentTexture(shadowMap, index: 1)
    encode(e, world)
    encode(e, glass)
    if highlight, let lines = lines, marks > 0 {
      e.setRenderPipelineState(wire)
      e.setDepthStencilState(overlayDepth)
      e.setVertexBuffer(lines, offset: 0, index: 0)
      e.drawPrimitives(type: .line, vertexStart: 0, vertexCount: 24, instanceCount: marks)
    }
  }
  func report() {
    var results: [String: Any] = [
      "device": device!.name, "screenHz": window?.screen?.maximumFramesPerSecond ?? 0,
      "pixels": [Int(drawableSize.width), Int(drawableSize.height)], "samples": sampleCount,
      "sha256": loaded.fingerprint,
      "triangles": count / 3, "sections": loaded.groups.count, "hud": hudChecks, "skipped": dropped,
      "blocks": loaded.blocks, "visible": window?.occlusionState.contains(.visible) ?? false,
    ]
    func stats(_ a: [Double]) -> [String: Double] {
      let s = a.sorted()
      if s.isEmpty { return [:] }
      return ["median": s[s.count / 2], "p95": s[Int(Double(s.count - 1) * 0.95)], "max": s.last!]
    }
    for (i, name) in ["turn", "near", "wall", "indoor"].enumerated() {
      let start = 30 + i * 120
      let seq = start..<(start + 120)
      let times = seq.compactMap { presented[$0] }.filter { $0 > 0 }
      let intervals = zip(times.dropFirst(), times).map { ($0 - $1) * 1000 }
      let busy = seq.compactMap { gpu[$0] }
      results[name] =
        [
          "presented": times.count,
          "fps": Double(intervals.count) * 1000 / max(1, intervals.reduce(0, +)),
          "drawnTriangles": stats(seq.compactMap { rendered[$0] }.map { Double($0) }),
          "intervalMs": stats(intervals), "gpuMs": stats(busy), "times": times, "gpu": busy,
        ] as [String: Any]
    }
    let raw = try! JSONSerialization.data(
      withJSONObject: results, options: [.prettyPrinted, .sortedKeys])
    try! raw.write(to: URL(fileURLWithPath: benchmark!), options: .atomic)
    NSApp.terminate(nil)
  }
}
final class Controller: NSObject, NSApplicationDelegate {
  var window: NSWindow!
  func applicationDidFinishLaunching(_ note: Notification) {
    do {
      let package = try JSONDecoder().decode(
        Package.self,
        from: Data(contentsOf: Bundle.main.url(forResource: "local", withExtension: "json")!))
      let data = try package.checkedData()
      let rect = NSRect(x: 0, y: 0, width: 1056, height: 712)
      window = NSWindow(
        contentRect: rect, styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered, defer: false)
      window.title =
        "Build Everything    ·    1 全景    2 入口    3 主厅    4 齿轮    5 星图    ·    WASD 移动    E/Q 升降    ⇧ 加速    拖动转向    滚动变焦"
      window.minSize = NSSize(width: 520, height: 360)
      let view = IslandView(frame: rect, device: MTLCreateSystemDefaultDevice()!)
      view.depthStencilPixelFormat = .depth32Float
      view.colorPixelFormat = .bgra8Unorm
      view.sampleCount = 4
      view.preferredFramesPerSecond = NSScreen.main?.maximumFramesPerSecond ?? 60
      if let i = CommandLine.arguments.firstIndex(of: "--bench") {
        view.benchmark = CommandLine.arguments[i + 1]
      }
      try view.prepare(package, data)
      if CommandLine.arguments.contains("--probe") {
        view.isPaused = true
        view.begin(package)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
          view.highlight = true
          view.refreshHighlight()
          DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            guard view.marks > 0 else { exit(2) }
            let texture = MTLTextureDescriptor.texture2DDescriptor(
              pixelFormat: .bgra8Unorm, width: 1056, height: 712, mipmapped: false)
            texture.textureType = .type2DMultisample
            texture.sampleCount = 4
            texture.usage = .renderTarget
            texture.storageMode = .private
            let pass = MTLRenderPassDescriptor()
            pass.colorAttachments[0].texture = view.device!.makeTexture(descriptor: texture)
            texture.pixelFormat = .depth32Float
            pass.depthAttachment.texture = view.device!.makeTexture(descriptor: texture)
            pass.depthAttachment.loadAction = .clear
            pass.depthAttachment.clearDepth = 1
            var times = [Double]()
            for i in 0..<24 {
              let cmd = view.queue.makeCommandBuffer()!
              let e = cmd.makeRenderCommandEncoder(descriptor: pass)!
              view.camera.yaw += 0.5
              view.drawScene(e)
              e.endEncoding()
              cmd.commit()
              cmd.waitUntilCompleted()
              guard cmd.status == .completed else { exit(3) }
              if i > 2 { times.append((cmd.gpuEndTime - cmd.gpuStartTime) * 1000) }
            }
            print(
              "offscreen v", view.current, "blocks", view.loaded.blocks, "highlights", view.marks,
              "gpu median ms", times.sorted()[10], "p95", times.sorted()[19])
            view.highlight = false
            view.refreshHighlight()
            guard view.marks == 0 && view.lines == nil else { exit(4) }
            print("H off", view.marks)
            exit(0)
          }
        }
        return
      }
      window.contentView = view
      view.installHUD()
      view.begin(package)
      window.delegate = view
      window.center()
      window.makeKeyAndOrderFront(nil)
      window.makeFirstResponder(view)
      if CommandLine.arguments.contains("--test-history") {
        for (i, key) in [20, 33, 30, 33, 37].enumerated() {
          DispatchQueue.main.asyncAfter(deadline: .now() + 1 + Double(i) * 0.7) {
            if let event = NSEvent.keyEvent(
              with: .keyDown, location: .zero, modifierFlags: [],
              timestamp: ProcessInfo.processInfo.systemUptime,
              windowNumber: self.window.windowNumber, context: nil, characters: "",
              charactersIgnoringModifiers: "", isARepeat: false, keyCode: UInt16(key))
            {
              view.keyDown(with: event)
            }
          }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4.7) { NSApp.terminate(nil) }
      }
      NSApp.activate(ignoringOtherApps: true)
    } catch {
      if CommandLine.arguments.contains("--bench") || CommandLine.arguments.contains("--probe") {
        fputs("\(error)\n", stderr)
        exit(1)
      }
      NSAlert(error: error).runModal()
      NSApp.terminate(nil)
    }
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows visible: Bool)
    -> Bool
  {
    window?.makeKeyAndOrderFront(nil)
    return true
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}
let app = NSApplication.shared
let controller = Controller()
app.setActivationPolicy(CommandLine.arguments.contains("--probe") ? .prohibited : .regular)
app.delegate = controller
app.run()
