# Hardware setup

**Dangerous voltage is present inside this CRT.** Keep the cabinet closed and refer internal servicing to qualified personnel. External RS-232 control uses the rear connector. [Sony PVM-1953MD operating instructions](https://www.ifixit.com/Document/TND5KRBChBdWC6tS/Sony%20Trinitron%20Color%20Video%20Monitor%20Operators%20Manual_EN_FR_SP.pdf)

1. Use a USB adapter with RS-232 voltage levels. An FTDI FT232R USB-to-RS-232 adapter was reported in the successful hardware setup. Bare TTL UART adapters use incompatible levels.
2. Use the rear 9-pin D-sub labeled **RS-232C**. The separate 8-pin mini-DIN is **REMOTE 1**. Match transmit, receive and ground to the adapter documentation and monitor pinout. Verify cable wiring for the specific adapter. The preserved captures do not specify the cable topology. [Sony PVM-1953MD service manual, printed page 2](https://markfixesstuff.com/wp-content/uploads/2026/10/Sony-PVM-1953MD-2053MD-Service-Manual.pdf#page=3)
3. Set the monitor to **REMOTE & LOCAL** for the initial test. Sony's operating documentation also describes **REMOTE ONLY** and **REMOTE OFF**. The captured status code `22` is labeled LOCAL by the operator and has confirmed inquiry replies. Its relationship to all documented menu modes remains unresolved. [Sony PVM-1953MD service manual, menu instructions](https://markfixesstuff.com/wp-content/uploads/2026/10/Sony-PVM-1953MD-2053MD-Service-Manual.pdf#page=14)
4. Identify the host port and pass it with `--port`. Run `python -m serial.tools.list_ports` to list ports. Example names include `/dev/ttyUSB0` on Linux, `/dev/cu.usbserial-…` on macOS, and `COM3` on Windows.
5. Start with a read-only `sony-pvm --port <port> status`. If the connection times out, check the selected port, permissions, cable wiring, remote menu and any other program holding the port. Add `--verbose` before `status` to see transmitted and received packets.

| Serial option | Verified setting |
| --- | --- |
| Baud | 9600 |
| Data bits | 8 |
| Parity | Even |
| Stop bits | 1 |
| RTS/CTS flow control | Disabled |
| XON/XOFF flow control | Disabled |
| DSR/DTR flow control | Disabled |
| Host RTS line | Asserted manually |
