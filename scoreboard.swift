import Foundation
import Vision
// Read each scoreboard crop locally. The source footage stays on this machine.
for file in CommandLine.arguments.dropFirst() {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    request.recognitionLanguages = ["en-US"]
    request.minimumTextHeight = 0.035
    do {
        try VNImageRequestHandler(url:URL(fileURLWithPath:file)).perform([request])
        let results = (request.results ?? []).compactMap { item -> [String:Any]? in
            guard let match = item.topCandidates(1).first else { return nil }
            let box = item.boundingBox
            return ["text":match.string,"confidence":match.confidence,"x":box.midX,"y":1.0-box.midY]
        }
        let data = try JSONSerialization.data(withJSONObject:results)
        print(String(decoding:data,as:UTF8.self))
    } catch { print("[]") }
}
