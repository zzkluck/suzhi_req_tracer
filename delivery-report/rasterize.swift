import Foundation
import PDFKit
import AppKit

let args = CommandLine.arguments
guard args.count >= 3, let doc = PDFDocument(url: URL(fileURLWithPath: args[1])) else { fputs("usage: rasterize pdf outdir [prefix] [width]\n", stderr); exit(1) }
let outdir = args[2]
let prefix = args.count > 3 ? args[3] : "page"
let targetW = CGFloat(Double(args.count > 4 ? args[4] : "1100") ?? 1100)
try? FileManager.default.createDirectory(atPath: outdir, withIntermediateDirectories: true)
print("pages: \(doc.pageCount)")
for i in 0..<doc.pageCount {
    guard let page = doc.page(at: i) else { continue }
    let box = page.bounds(for: .mediaBox)
    let h = targetW * box.height / box.width
    let img = NSImage(size: NSSize(width: targetW, height: h))
    img.lockFocus()
    NSColor.white.setFill()
    NSRect(x: 0, y: 0, width: targetW, height: h).fill()
    if let ctx = NSGraphicsContext.current?.cgContext {
        ctx.saveGState()
        ctx.scaleBy(x: targetW / box.width, y: targetW / box.width)
        page.draw(with: .mediaBox, to: ctx)
        ctx.restoreGState()
    }
    img.unlockFocus()
    guard let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff), let png = rep.representation(using: .png, properties: [:]) else { continue }
    let name = String(format: "%@-%02d.png", prefix, i + 1)
    try png.write(to: URL(fileURLWithPath: outdir).appendingPathComponent(name))
}
