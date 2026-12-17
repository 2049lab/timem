// Decode a decision and its supporting evidence from a Python worker.
// python examples/connector.py | swift examples/Trace.swift
import Foundation

struct Reference: Decodable, Equatable {
    let user, stream, source: String
    let version: Int
}

struct Link: Decodable, Equatable {
    let ref: Reference
    let part: Int
}

struct Segment: Decodable {
    let ref: Reference
    let part: Int
    let text, locator: String
    let basis: [Link]
}

let bytes = FileHandle.standardInput.readDataToEndOfFile()
let trace = try JSONDecoder().decode([Segment].self, from: bytes)
guard let decision = trace.first else { fatalError("Missing decision") }
print(decision.text)
for link in decision.basis {
    guard let source = trace.first(where: { $0.ref == link.ref && $0.part == link.part }) else {
        print("Evidence outside this trace")
        continue
    }
    // A host must check access again before retrieving the original.
    print("\(source.ref.stream)/\(source.ref.source) v\(source.ref.version) \(source.locator) · \(source.text)")
}
