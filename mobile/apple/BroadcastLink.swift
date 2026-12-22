import Foundation
import Network

/// Messages between the app and its broadcast extension: kind (1 byte), length (4 bytes), then the content.
/// Numbers are big-endian Int32.
// shortcut: another app on this phone could hold the port and receive the picture if the user starts a broadcast
// while Deskvia is not running. App Groups would prevent that but break under sideloading tools that rename them;
// use one once the app is signed with a paid Apple developer account.
enum BroadcastLink {
  enum Kind: UInt8 {
    case size = 1    // extension: screen width, height
    case frame = 2   // extension: key frame, width, height, H.264 (Annex B)
    case start = 3   // app: width, height, frames per second, kbps
    case stop = 4    // app
    case key = 5     // app: send a key frame
  }

  static let port: NWEndpoint.Port = 47391
  private static let limit = 8 * 1024 * 1024

  static func data(_ values: [Int32]) -> Data {
    values.reduce(into: Data()) { data, value in
      withUnsafeBytes(of: value.bigEndian) { data.append(contentsOf: $0) }
    }
  }

  static func numbers(_ data: Data) -> [Int32] {
    let bytes = [UInt8](data)
    return stride(from: 0, to: bytes.count / 4 * 4, by: 4).map { i in
      Int32(bitPattern: bytes[i..<i + 4].reduce(UInt32(0)) { $0 << 8 | UInt32($1) })
    }
  }

  static func send(_ kind: Kind, _ content: Data, on connection: NWConnection, done: (() -> Void)? = nil) {
    var message = Data([kind.rawValue])
    message.append(data([Int32(content.count)]))
    message.append(content)
    connection.send(content: message, completion: .contentProcessed { _ in done?() })
  }

  static func receive(on connection: NWConnection, message: @escaping (Kind, Data) -> Void,
                      ended: @escaping () -> Void) {
    connection.receive(minimumIncompleteLength: 5, maximumLength: 5) { head, _, _, _ in
      guard let head, head.count == 5, let kind = Kind(rawValue: head[head.startIndex]),
            let length = numbers(Data(head.dropFirst())).first, 0...limit ~= Int(length)
      else {
        connection.cancel()
        return ended()
      }
      if length == 0 {
        message(kind, Data())
        return receive(on: connection, message: message, ended: ended)
      }
      connection.receive(minimumIncompleteLength: Int(length), maximumLength: Int(length)) { body, _, _, _ in
        guard let body, body.count == Int(length) else {
          connection.cancel()
          return ended()
        }
        message(kind, body)
        receive(on: connection, message: message, ended: ended)
      }
    }
  }
}
