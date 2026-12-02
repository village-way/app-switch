import AppKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
            bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
        let context = NSGraphicsContext.current!.cgContext
        context.scaleBy(x: CGFloat(pixels) / 100, y: CGFloat(pixels) / 100)
        let tile = NSBezierPath(roundedRect: NSRect(x: 7, y: 7, width: 86, height: 86), xRadius: 20, yRadius: 20)
        NSGradient(starting: NSColor(srgbRed: 0.42, green: 0.36, blue: 0.87, alpha: 1),
                   ending: NSColor(srgbRed: 0.20, green: 0.18, blue: 0.53, alpha: 1))!.draw(in: tile, angle: -65)
        context.setLineWidth(6)
        context.setLineCap(.round)
        context.setLineJoin(.round)
        for (y, flip, color) in [(61.0, false, NSColor.white),
                                  (39.0, true, NSColor(srgbRed: 0.64, green: 0.95, blue: 0.85, alpha: 1))] {
            func x(_ x: Double) -> Double { flip ? 100 - x : x }
            context.setStrokeColor(color.cgColor)
            context.move(to: CGPoint(x: x(28), y: y))
            context.addLine(to: CGPoint(x: x(70), y: y))
            context.move(to: CGPoint(x: x(61), y: y + 9))
            context.addLine(to: CGPoint(x: x(70), y: y))
            context.addLine(to: CGPoint(x: x(61), y: y - 9))
            context.strokePath()
        }
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        try image.representation(using: .png, properties: [:])!.write(to:
            folder.appendingPathComponent("icon_\(size)x\(size)\(suffix).png"))
    }
}
