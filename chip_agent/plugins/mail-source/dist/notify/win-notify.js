var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
var win_notify_exports = {};
__export(win_notify_exports, {
  notifyImportant: () => notifyImportant,
  notifyOfflineBacklog: () => notifyOfflineBacklog,
  notifyP0: () => notifyP0
});
module.exports = __toCommonJS(win_notify_exports);
var import_child_process = require("child_process");
const PS_NOTIFY = [
  "$title = [System.Security.SecurityElement]::Escape($env:CHIP_NOTIFY_TITLE)",
  "$body = [System.Security.SecurityElement]::Escape($env:CHIP_NOTIFY_BODY)",
  "$shown = $false",
  "try {",
  "  [Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime] | Out-Null",
  "  [Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom,ContentType=WindowsRuntime] | Out-Null",
  "  $xml = New-Object Windows.Data.Xml.Dom.XmlDocument",
  `  $xml.LoadXml('<toast scenario="alert"><visual><binding template="ToastGeneric"><text>' + $title + '</text><text>' + $body + '</text></binding></visual></toast>')`,
  "  $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'",
  "  $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)",
  "  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)",
  "  $shown = $true",
  "} catch { }",
  "if (-not $shown) {",
  "  try {",
  "    Add-Type -AssemblyName System.Windows.Forms",
  "    $n = New-Object System.Windows.Forms.NotifyIcon",
  "    $n.Icon = [System.Drawing.SystemIcons]::Information",
  "    $n.Visible = $true",
  "    $n.BalloonTipTitle = $env:CHIP_NOTIFY_TITLE",
  "    $n.BalloonTipText = $env:CHIP_NOTIFY_BODY",
  "    $n.ShowBalloonTip(8000)",
  "    Start-Sleep -Seconds 9",
  "    $n.Dispose()",
  "  } catch { }",
  "}"
].join("\n");
const PS_POPUP = `Add-Type -AssemblyName PresentationFramework
$esc = { param($s) [System.Security.SecurityElement]::Escape([string]$s) }
$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        Topmost="True" ShowInTaskbar="False" ResizeMode="NoResize"
        Width="430" SizeToContent="Height" Title="P0">
  <Border Background="#FFFFFFFF" CornerRadius="12">
    <Border BorderBrush="#FFC4DAF2" BorderThickness="1" CornerRadius="12">
      <StackPanel Margin="22,18,22,18">
        <StackPanel Orientation="Horizontal">
          <Ellipse Width="10" Height="10" Fill="#FF0F74C5" Margin="0,0,9,0" VerticalAlignment="Center"/>
          <TextBlock Text="__LEVEL__" Foreground="#FF0F74C5" FontWeight="Bold" FontSize="13" Margin="0,0,14,0"/>
          <TextBlock Text="__SENDER__" Foreground="#FF6B7280" FontSize="13" VerticalAlignment="Center" TextTrimming="CharacterEllipsis"/>
        </StackPanel>
        <TextBlock Text="__SUBJECT__" Foreground="#FF1F2328" FontSize="15" FontWeight="SemiBold" Margin="0,12,0,0" TextWrapping="Wrap"/>
        <TextBlock Text="__ANALYSIS__" Foreground="#FF57606A" FontSize="13" Margin="0,9,0,0" TextWrapping="Wrap"/>
        <Button x:Name="BtnOk" Content="知道了" HorizontalAlignment="Right" Margin="0,16,0,0"
                Foreground="White" Background="#FF0F74C5" BorderBrush="#FF0F74C5" Cursor="Hand" Padding="20,5" FontSize="13" FontWeight="SemiBold"/>
      </StackPanel>
    </Border>
  </Border>
</Window>
'@
$xaml = $xaml.Replace("__LEVEL__", "P0 紧急邮件")
$xaml = $xaml.Replace("__SENDER__", (& $esc $env:CHIP_SENDER)).Replace("__SUBJECT__", (& $esc $env:CHIP_SUBJECT)).Replace("__ANALYSIS__", (& $esc $env:CHIP_ANALYSIS))
$win = [System.Windows.Markup.XamlReader]::Load([System.Xml.XmlReader]::Create([System.IO.StringReader]::new($xaml)))
$btn = $win.FindName("BtnOk")
$btn.Add_Click({ $win.Close() })
$win.Add_ContentRendered({
  $wa = [System.Windows.SystemParameters]::WorkArea
  $win.Left = $wa.Right - $win.ActualWidth - 14
  $win.Top = $wa.Bottom - $win.ActualHeight - 14
})
$win.ShowDialog() | Out-Null`;
function runPs(script, env, detached) {
  try {
    const child = (0, import_child_process.spawn)(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-Command", script],
      {
        env: { ...process.env, ...env },
        windowsHide: true,
        stdio: "ignore",
        detached
      }
    );
    if (detached) child.unref();
    child.on("error", () => {
    });
  } catch {
  }
}
function showToast(title, body) {
  runPs(PS_NOTIFY, { CHIP_NOTIFY_TITLE: title, CHIP_NOTIFY_BODY: body }, false);
}
function showPopup(sender, subject, analysis) {
  runPs(PS_POPUP, { CHIP_SENDER: sender, CHIP_SUBJECT: subject, CHIP_ANALYSIS: analysis }, false);
}
function notifyP0(mail) {
  notifyImportant("P0", mail);
}
function notifyImportant(level, mail) {
  const analysis = mail.analysis || mail.classification_reason || "";
  if (level === "P0") {
    showPopup(mail.senderName, mail.subject, analysis || "请立即处理");
  } else {
    const title = "🟠 P1 邮件 - " + mail.senderName;
    const body = mail.subject + (analysis ? "\n" + analysis : "");
    showToast(title, body);
  }
}
function notifyOfflineBacklog(count) {
  showToast("ChipAgent邮件同步", "ChipAgent离线期间收到 " + count + " 封新邮件");
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  notifyImportant,
  notifyOfflineBacklog,
  notifyP0
});
