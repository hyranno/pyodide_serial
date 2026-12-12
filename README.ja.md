# pyodide_serial

[English](README.md)

[Pyodide](https://pyodide.org/)(JupyterLite、PyScript)上で、[Web Serial API](https://developer.mozilla.org/ja/docs/Web/API/Web_Serial_API) を使った
pyserial 互換の **同期** シリアルポートを提供します。

PC 上で pyvisa-py(`@py`)と `ASRL` リソースを使って書いた PyVISA のスクリプトを、
書き換えずにブラウザで動かすことが目標です。

## 状態

実験段階で、PyPI にはまだ公開していません。Chromium と Firefox で模擬ポートを使って動くことを確かめました。
実機での確認は途中です。

- 使い方: [doc/usage.md](doc/usage.md)(英語)
- 機器メーカー向け、自社の機器を操作するノートブックの公開方法: [doc/device-sites.md](doc/device-sites.md)(英語)

## 開発

[doc/dev/setup.md](doc/dev/setup.md)(英語)を見てください。

## ライセンス

次のどちらかを選んで利用できます。

- Apache License, Version 2.0([LICENSE-APACHE](LICENSE-APACHE))
- MIT license([LICENSE-MIT](LICENSE-MIT))

Copyright (c) 2026 hyranno and pyodide_serial contributors
