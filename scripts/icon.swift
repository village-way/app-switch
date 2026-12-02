import AppKit

func roundedPolygon(_ corners: [(CGPoint, CGFloat)]) -> CGPath {
    let path = CGMutablePath()
    let count = corners.count
    let last = corners[count - 1].0
    let first = corners[0].0
    path.move(to: CGPoint(x: (last.x + first.x) / 2, y: (last.y + first.y) / 2))
    for i in 0..<count {
        let current = corners[i]
        let next = corners[(i + 1) % count].0
        path.addArc(tangent1End: current.0, tangent2End: next, radius: current.1)
    }
    path.closeSubpath()
    return path
}

func drawBlock(in context: CGContext, path: CGPath, topColor: NSColor, bottomColor: NSColor, rimColor: NSColor) {
    // Soft ambient shadow
    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -2.2), blur: 4.5,
                      color: NSColor(srgbRed: 0.03, green: 0.04, blue: 0.09, alpha: 0.55).cgColor)
    context.addPath(path)
    context.setFillColor(bottomColor.cgColor)
    context.fillPath()
    context.restoreGState()

    // Main block gradient fill
    context.saveGState()
    context.addPath(path)
    context.clip()
    let gradient = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [topColor.cgColor, bottomColor.cgColor] as CFArray,
        locations: [0, 1]
    )!
    let bounds = path.boundingBox
    context.drawLinearGradient(
        gradient,
        start: CGPoint(x: bounds.minX, y: bounds.maxY),
        end: CGPoint(x: bounds.maxX, y: bounds.minY),
        options: []
    )

    // Subtle upper bevel highlight inside the block
    context.setStrokeColor(rimColor.cgColor)
    context.setLineWidth(1.6)
    context.addPath(path)
    context.strokePath()
    context.restoreGState()
}

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
let leftCorners: [(CGPoint, CGFloat)] = [
    (CGPoint(x: 22.0, y: 75.0), 11.0),
    (CGPoint(x: 57.5, y: 75.0), 3.2),
    (CGPoint(x: 40.5, y: 35.0), 6.0),
    (CGPoint(x: 22.0, y: 35.0), 10.0),
]
let rightCorners = leftCorners.map { (CGPoint(x: 100.0 - $0.0.x, y: 100.0 - $0.0.y), $0.1) }
let leftPath = roundedPolygon(leftCorners)
let rightPath = roundedPolygon(rightCorners)

for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let image = NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
        )!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
        let context = NSGraphicsContext.current!.cgContext
        context.setAllowsAntialiasing(true)
        context.setShouldAntialias(true)
        context.scaleBy(x: CGFloat(pixels) / 100, y: CGFloat(pixels) / 100)

        // macOS squircle-proportioned base tile
        let tileRect = NSRect(x: 7, y: 7, width: 86, height: 86)
        let tile = NSBezierPath(roundedRect: tileRect, xRadius: 20, yRadius: 20)

        context.saveGState()
        context.setShadow(offset: CGSize(width: 0, height: -1.5), blur: 3.0,
                          color: NSColor(srgbRed: 0, green: 0, blue: 0, alpha: 0.28).cgColor)
        NSColor(srgbRed: 0.08, green: 0.09, blue: 0.15, alpha: 1).setFill()
        tile.fill()
        context.restoreGState()

        NSGradient(
            starting: NSColor(srgbRed: 0.17, green: 0.19, blue: 0.30, alpha: 1),
            ending: NSColor(srgbRed: 0.07, green: 0.08, blue: 0.14, alpha: 1)
        )!.draw(in: tile, angle: -80)

        // Subtle inner glass rim on the tile
        context.saveGState()
        tile.addClip()
        let innerRim = NSBezierPath(roundedRect: tileRect.insetBy(dx: 0.6, dy: 0.6), xRadius: 19.4, yRadius: 19.4)
        innerRim.lineWidth = 1.2
        NSColor(srgbRed: 0.65, green: 0.70, blue: 0.92, alpha: 0.20).setStroke()
        innerRim.stroke()
        context.restoreGState()

        // Left block (Codex indigo-violet) & Right block (Antigravity mint-teal)
        drawBlock(
            in: context,
            path: leftPath,
            topColor: NSColor(srgbRed: 0.48, green: 0.44, blue: 1.00, alpha: 1),
            bottomColor: NSColor(srgbRed: 0.34, green: 0.29, blue: 0.85, alpha: 1),
            rimColor: NSColor(srgbRed: 0.76, green: 0.74, blue: 1.00, alpha: 0.55)
        )
        drawBlock(
            in: context,
            path: rightPath,
            topColor: NSColor(srgbRed: 0.42, green: 0.96, blue: 0.79, alpha: 1),
            bottomColor: NSColor(srgbRed: 0.20, green: 0.78, blue: 0.61, alpha: 1),
            rimColor: NSColor(srgbRed: 0.78, green: 1.00, blue: 0.93, alpha: 0.55)
        )

        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        try image.representation(using: .png, properties: [:])!.write(
            to: folder.appendingPathComponent("icon_\(size)x\(size)\(suffix).png")
        )
    }
}
