# pyodide_serial

[English](README.md)

[Pyodide](https://pyodide.org/)(JupyterLite、PyScript)上で、[Web Serial API](https://developer.mozilla.org/ja/docs/Web/API/Web_Serial_API) を使った
pyserial 互換の **同期** シリアルポートを提供します。

PC 上で pyvisa-py(`@py`)と `ASRL` リソースを使って書いた PyVISA のスクリプトを、
書き換えずにブラウザで動かすことが目標です。

`USB` リソース(USBTMC の計測器)も [WebUSB API](https://developer.mozilla.org/ja/docs/Web/API/WebUSB_API) で動きますが、
**シリアルポートにはない条件があります**。

- Windows: 一般的な市販の計測器では、管理者がドライバを WinUSB に差し替える必要があります。差し替えると、
  NI-VISA やメーカーの VISA ライブラリを使うソフトからは、その計測器が見えなくなります。
- Linux: 管理者が udev ルールを追加し、カーネルの `usbtmc` モジュールが計測器をつかまないようにする必要があります。
- Firefox: WebUSB がないため使えません。

計測器にシリアルポート(RS-232 や仮想 COM ポート)があれば、たいていはそちらを使うほうが簡単です。詳しくは
[USB instruments](doc/usage.md#usb-instruments)(英語)を見てください。

## 状態

実験段階で、API は変わることがあります。Windows の Chrome では実機で、Linux の Chromium と Firefox では模擬ポートで
動くことを確かめました。Linux での実機と、Firefox での実機はまだ確かめていません。
USBTMC は模擬の機器でしか確かめていません。

- 手元の機器で試す: [デモ](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=demo.ipynb)(先に、許可についての注意書きを読んでください)
- 手元の機器が問題なく使えるか、何に気をつければよいかを調べる: [機器の確認](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=device-check.ipynb)(英語)
- 使い方: [doc/usage.md](doc/usage.md)(英語)
- 機器メーカー向け、自社の機器を操作するノートブックの公開方法: [doc/device-sites.md](doc/device-sites.md)(英語)

## 開発

[doc/dev/setup.md](doc/dev/setup.md)(英語)を見てください。

## ライセンス

次のどちらかを選んで利用できます。

- Apache License, Version 2.0([LICENSE-APACHE](LICENSE-APACHE))
- MIT license([LICENSE-MIT](LICENSE-MIT))

Copyright (c) 2026 hyranno and pyodide_serial contributors
