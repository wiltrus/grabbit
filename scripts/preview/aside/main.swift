// Checks that several downloads can ask Aside for a file at the same time. Its tool starts a moment after the script is
// written, so one that the next download writes over gives the wrong file.
import Foundation

let scripts = (1...3).map { captureScript(files: ["https://a.example/grabbit-\($0).jpg"])! }
let texts = scripts.map { try! String(contentsOf: $0, encoding: .utf8) }
scripts.forEach { try? FileManager.default.removeItem(at: $0) }
for n in 1...3 where (1...3).filter({ texts[n - 1].contains("grabbit-\($0).jpg") }) != [n] {
    print("FAIL download \(n) asks for the file of another")
    exit(1)
}
print("ok   each download asks Aside for its own file")
