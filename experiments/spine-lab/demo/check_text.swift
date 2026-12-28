// Local review gate. Never print recognized strings or names of files.
import Foundation
import Vision

guard CommandLine.arguments.count == 2 else { exit(2) }
let url = URL(fileURLWithPath: CommandLine.arguments[1])
let files = try FileManager.default.contentsOfDirectory(at: url, includingPropertiesForKeys: nil)
guard !files.isEmpty else { exit(2) }
for file in files {
    guard file.pathExtension == "png" else { exit(2) }
    for level in [VNRequestTextRecognitionLevel.fast, .accurate] {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = level
        request.usesLanguageCorrection = false
        request.minimumTextHeight = 0.008
        do {
            try VNImageRequestHandler(url: file).perform([request])
            guard let results = request.results else { exit(2) }
            if !results.isEmpty {
                try FileManager.default.removeItem(at: file)
                break
            }
        } catch { exit(2) }
    }
}
