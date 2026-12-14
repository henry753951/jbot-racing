import RacingLink
import RacingWire
import SwiftUI

/// Starts and stops a run on the robot. The label is kept for the next run.
struct RecordSection: View {
    let link: RacerLink
    @AppStorage("record.label") private var label = "lap"

    var body: some View {
        Section {
            if let run = link.latest?.recording {
                LabeledContent("Run", value: run)
                LabeledContent("Frames") {
                    Text(link.latest?.recordedFrames ?? 0, format: .number)
                        .monospacedDigit()
                }
                Button("Stop Recording", role: .destructive) {
                    link.send(.record(RecordMessage(on: false, label: label)))
                }
            } else {
                LabeledContent("Label") {
                    TextField("Label", text: $label, prompt: Text(verbatim: "lap_1"))
                        .keyboardType(.asciiCapable)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .multilineTextAlignment(.trailing)
                        .submitLabel(.done)
                }
                Button("Start Recording") {
                    link.send(.record(RecordMessage(on: true, label: label)))
                }
                .disabled(!RunLabel.isValid(label) || link.latest == nil)
            }
        } header: {
            Text("Recording")
        } footer: {
            if link.latest?.recording == nil, !RunLabel.isValid(label) {
                Text("Use up to \(RunLabel.maxLength) lowercase letters, digits, _ or -.")
            } else {
                Text("The robot saves each run as its start time and the label.")
            }
        }
    }
}
