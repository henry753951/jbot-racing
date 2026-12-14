import RacingDesign
import RacingLink
import SwiftUI

/// Which racer to use and how the link is doing.
struct ConnectionSection: View {
    let link: RacerLink

    var body: some View {
        Section {
            NavigationLink {
                AddressForm(link: link)
            } label: {
                LabeledContent {
                    Text(verbatim: link.address?.description ?? String(localized: "Not Set"))
                } label: {
                    Label("Racer", systemImage: "antenna.radiowaves.left.and.right")
                }
            }
            LabeledContent("Status") {
                StatusLabel(statusTitle, tone: statusTone)
            }
            if link.state == .connected, let hello = link.hello {
                LabeledContent("Robot", value: hello.name)
                LabeledContent("Camera") {
                    Text("\(hello.cameraWidth) × \(hello.cameraHeight) at \(hello.cameraFps) fps")
                        .monospacedDigit()
                }
            }
            if let address = link.address {
                if link.state == .disconnected {
                    Button("Connect") { link.connect(to: address) }
                } else {
                    Button("Disconnect", role: .destructive) { link.disconnect() }
                }
            }
        } header: {
            Text("Connection")
        } footer: {
            if case .waitingToRetry = link.state, let error = link.lastError {
                Text(error.localizedDescription)
            } else {
                Text("The app reconnects to this racer on launch.")
            }
        }
    }

    private var statusTitle: String {
        switch link.state {
        case .disconnected: String(localized: "Not connected")
        case .connecting: String(localized: "Connecting…")
        case .connected: String(localized: "Connected")
        case let .waitingToRetry(_, delay):
            String(
                localized: "Retrying in \(delay.formatted(.units(allowed: [.seconds, .milliseconds], width: .narrow)))",
            )
        }
    }

    private var statusTone: StatusTone {
        switch link.state {
        case .disconnected: .neutral
        case .connecting: .pending
        case .connected: .positive
        case .waitingToRetry: .negative
        }
    }
}

/// The racer's address typed in: a host, or host:port when it is not on 8770.
private struct AddressForm: View {
    let link: RacerLink
    @State private var text: String
    @Environment(\.dismiss) private var dismiss

    init(link: RacerLink) {
        self.link = link
        _text = State(initialValue: (link.address ?? RacerAddress.saved())?.description ?? "")
    }

    var body: some View {
        Form {
            Section {
                TextField("Address", text: $text, prompt: Text(verbatim: "192.168.1.20"))
                    // `.URL` keeps the last input mode, e.g. Zhuyin; ASCII-capable
                    // guarantees a Latin keyboard for host names and addresses.
                    .keyboardType(.asciiCapable)
                    .textContentType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.go)
                    .onSubmit(connect)
            } footer: {
                Text("The robot’s host name or IP address. Add :port if the racer doesn’t use 8770.")
            }
            Section {
                Button("Connect", action: connect)
                    .disabled(address == nil)
            }
        }
        .navigationTitle("Racer Address")
        .navigationBarTitleDisplayMode(.inline)
    }

    private var address: RacerAddress? {
        RacerAddress(text)
    }

    private func connect() {
        guard let address else { return }
        address.save()
        link.connect(to: address)
        dismiss()
    }
}
