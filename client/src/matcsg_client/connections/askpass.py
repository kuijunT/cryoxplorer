"""One native WinForms prompt per OpenSSH challenge, independent of the web client."""

import ctypes
import importlib
import os
import re
import sys
from ctypes.wintypes import DWORD, RECT
from pathlib import Path

from matcsg_client.connections.desktop import CancelEvent

# Only OpenSSH's explicit first-contact question can return "yes".
_FINGERPRINT = re.compile(r"(?m)^([\w-]+) key fingerprint is (SHA256:[A-Za-z0-9+/]{43})\.?\s*$")
_HOST = re.compile(r"^The authenticity of host '([^'\r\n]+)' can't be established\.")


def challenge(prompt: str, hint: str = "") -> tuple[str, str]:
    """Identify a challenge without guessing the answer to an unknown confirmation."""
    prompt = prompt.strip().replace("\r\n", "\n")
    lower = prompt.lower()
    if not prompt or len(prompt) > 16384 or "identification has changed" in lower or "revoked host key" in lower:
        raise ValueError("Unsafe SSH challenge")
    if "authenticity of host" in lower or "continue connecting" in lower or "key fingerprint is" in lower:
        peer = _HOST.match(prompt)
        key = _FINGERPRINT.search(prompt)
        if (
            not peer
            or not key
            or not re.search(r"Are you sure you want to continue connecting \(yes/no(?:/\[fingerprint\])?\)\?$", prompt)
        ):
            raise ValueError("Incomplete host fingerprint")
        return "host", f"{peer[1]}\n{key[1]}  {key[2]}"
    if hint or "yes/no" in lower:
        raise ValueError("Unsupported SSH confirmation")
    if "passphrase" in lower:
        kind = "key"
    elif any(word in lower for word in ("code", "otp", "token", "验证码")):
        kind = "otp"
    elif "password" in lower or "密码" in lower:
        kind = "password"
    else:
        kind = "challenge"
    return kind, "".join(c for c in prompt if c.isprintable() or c == "\n")[:512]


def _dialog(kind, text, event):
    """Show a modal native control. Only the public host fingerprint can be copied."""
    clr = importlib.import_module("clr")
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    forms = importlib.import_module("System.Windows.Forms")
    drawing = importlib.import_module("System.Drawing")
    process = importlib.import_module("System.Diagnostics").Process
    owner = process.GetProcessById(int(os.environ["MATCSG_SSH_OWNER"]))
    zh = os.environ.get("MATCSG_SSH_LANGUAGE") != "en"
    dark = os.environ.get("MATCSG_SSH_THEME") == "dark"
    trust = kind == "host"
    titles = {
        "host": ("核对服务器指纹", "Verify server fingerprint"),
        "password": ("服务器密码", "Server password"),
        "key": ("SSH 私钥口令", "SSH key passphrase"),
        "otp": ("动态验证码", "Verification code"),
        "challenge": ("SSH 身份验证", "SSH authentication"),
    }
    forms.Application.EnableVisualStyles()
    form = forms.Form()
    timer = forms.Timer()
    try:
        form.SuspendLayout()
        form.Text = "MATCSG  ·  SSH  ·  " + os.environ["MATCSG_SSH_HOST"]
        form.FormBorderStyle = forms.FormBorderStyle.FixedDialog
        form.MaximizeBox = form.MinimizeBox = False
        form.StartPosition = forms.FormStartPosition.CenterScreen
        form.AutoScaleMode = forms.AutoScaleMode.Dpi
        form.AutoScaleDimensions = drawing.SizeF(96, 96)
        form.ClientSize = drawing.Size(540, 320)
        form.Font = drawing.Font("Microsoft YaHei UI" if zh else "Segoe UI", 10.0)
        color = drawing.ColorTranslator.FromHtml
        form.BackColor = color("#202226" if dark else "#ffffff")
        form.ForeColor = color("#f4f5f7" if dark else "#191b20")
        icon = Path(sys.executable).parent / "Lib/site-packages/matcsg_client/static/crystal.ico"
        if icon.is_file():
            form.Icon = drawing.Icon(str(icon))

        def add(control, value, x, y, w, h):
            control.SetBounds(x, y, w, h)
            control.Text = value
            control.ForeColor = form.ForeColor
            control.BackColor = form.BackColor
            form.Controls.Add(control)
            return control

        title = add(forms.Label(), titles[kind][0 if zh else 1], 26, 20, 488, 35)
        title.Font = drawing.Font(form.Font.FontFamily, 15.0, drawing.FontStyle.Bold)
        host = add(forms.Label(), os.environ["MATCSG_SSH_HOST"], 26, 61, 488, 26)
        host.AutoEllipsis = True
        note = (
            (
                "请向管理员核对完整指纹。确认后由 OpenSSH 记住此服务器。"
                if zh
                else "Check this fingerprint with your administrator. OpenSSH will remember this server."
            )
            if trust
            else text
        )
        message = add(forms.TextBox(), "", 28, 96, 484, 62)
        message.Multiline = message.ReadOnly = True
        message.BorderStyle = getattr(forms.BorderStyle, "None")
        message.ScrollBars = forms.ScrollBars.Vertical
        message.Text = note.replace("\n", "\r\n")
        message.TabStop = False
        field = add(forms.TextBox(), "", 28, 170, 484, 62 if trust else 32)
        field.BackColor = color("#30343b" if dark else "#f3f5f8")
        field.Font = drawing.Font("Consolas" if trust else form.Font.Name, 10.0 if trust else 12.0)
        if trust:
            field.Multiline = field.ReadOnly = True
            field.ScrollBars = forms.ScrollBars.Vertical
            field.Text = text.replace("\n", "\r\n")
            copy = add(forms.Button(), "复制指纹" if zh else "Copy fingerprint", 28, 258, 144, 38)

            def copy_key(sender, args):
                field.SelectionStart = field.Text.rindex("SHA256:")
                field.SelectionLength = 50
                field.Copy()

            copy.Click += copy_key
        else:
            field.UseSystemPasswordChar = True
            # Windows password controls disable copying but still allow password-manager paste.
            field.MaxLength = 1022
            privacy = "仅发送给本机 OpenSSH，不保存。" if zh else "Sent only to local OpenSSH. Never saved."
            add(forms.Label(), privacy, 26, 210, 488, 28)
        cancel = add(forms.Button(), "取消" if zh else "Cancel", 276, 258, 96, 38)
        confirm = ("信任并连接" if zh else "Trust and connect") if trust else ("继续" if zh else "Continue")
        accept = add(forms.Button(), confirm, 380, 258, 132, 38)
        accept.BackColor = color("#f1f3f5" if dark else "#1b1d22")
        accept.ForeColor = form.BackColor
        accept.FlatStyle = forms.FlatStyle.Flat
        cancel.DialogResult = forms.DialogResult.Cancel
        accept.DialogResult = forms.DialogResult.OK
        form.CancelButton = cancel
        if not trust:
            form.AcceptButton = accept

        def position(sender, args):
            if sys.platform == "win32":
                hwnd = ctypes.c_void_p(owner.MainWindowHandle.ToInt64())
                user = ctypes.WinDLL("user32")
                rect = RECT()
                if hwnd.value and user.GetWindowRect(hwnd, ctypes.byref(rect)):
                    user.SetWindowLongPtrW(ctypes.c_void_p(form.Handle.ToInt64()), -8, hwnd)
                    form.Left = (rect.left + rect.right - form.Width) // 2
                    form.Top = (rect.top + rect.bottom - form.Height) // 2
            (cancel if trust else field).Focus()
            form.Activate()

        def poll(sender, args):
            if event.cancelled() or owner.HasExited:
                form.Close()

        form.ResumeLayout(True)
        form.Shown += position
        timer.Interval = 150
        timer.Tick += poll
        timer.Start()
        if not event.cancelled() and form.ShowDialog() == forms.DialogResult.OK and not event.cancelled():
            return "yes" if trust else field.Text
        return None
    finally:
        timer.Dispose()
        form.Dispose()
        owner.Dispose()


def main() -> int:
    """Write one UTF-8 response to the inherited OpenSSH pipe, never a terminal or file."""
    if sys.platform != "win32" or len(sys.argv) != 2 or not os.environ.get("MATCSG_SSH_CANCEL"):
        return 1
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetStdHandle.restype = ctypes.c_void_p
    pipe = ctypes.c_void_p(kernel.GetStdHandle(-11))
    if not pipe.value or kernel.GetFileType(pipe) != 3:  # FILE_TYPE_PIPE
        return 1
    event = CancelEvent(os.environ["MATCSG_SSH_CANCEL"])
    try:
        kind, text = challenge(sys.argv[1], os.environ.get("SSH_ASKPASS_PROMPT", ""))
        if event.cancelled():
            return 1
        reply = _dialog(kind, text, event)
        if reply is None or event.cancelled():
            event.cancel()
            return 1
        data = reply.encode("utf-8") + b"\n"
        if len(data) > 1023 or any(part in reply for part in ("\n", "\r", "\0")):
            return 1
        written = DWORD()
        if kernel.WriteFile(pipe, data, len(data), ctypes.byref(written), None) and written.value == len(data):
            return 0
        return 1
    finally:
        event.close()
