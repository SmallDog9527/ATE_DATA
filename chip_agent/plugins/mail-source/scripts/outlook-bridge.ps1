# PowerShell 桥接脚本：Outlook COM 读取邮件
# 由 Node.js child_process 调用，通过 stdout 输出 JSON
# 用法: powershell -File outlook-bridge.ps1 -Mode <count|fetch|watch|detail> [参数]

param(
    [Parameter(Mandatory=$true)]
    [string]$Mode,
    [string]$SinceDate = "",
    [int]$BatchSize = 50,
    [int]$Offset = 0,
    [string]$EntryId = "",
    [int]$AttIndex = 0,
    [string]$Cid = "",
    [string]$OutFile = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

try {
    # ── 守门 v2（2026-11-02）：没在跑时查「Outlook 配置档案」再决定 ──
    # 有档案（用过 Outlook）→ 放行：COM 自动拉起，邮件照常同步。
    #   （10-29 v1 一律拦截 → 冷启动竞速：小芯先起、Outlook 后起，
    #     启动那一刻同步失败后永不再试 → 邮件冻结好几天，这是根因。）
    # 无档案（首次设置向导未走完）→ 仍拦截：绝不把向导弹到用户屏幕上。
    if (-not (Get-Process -Name OUTLOOK -ErrorAction SilentlyContinue)) {
        $hasProfile = $false
        foreach ($k in @(
            'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Windows Messaging Subsystem\Profiles',
            'HKCU:\Software\Microsoft\Office\16.0\Outlook\Profiles'
        )) {
            try { if (Test-Path $k -and @(Get-ChildItem $k -ErrorAction SilentlyContinue).Count -gt 0) { $hasProfile = $true } } catch { }
        }
        if (-not $hasProfile) {
            Write-Output @{ error = "OUTLOOK_NOT_CONFIGURED"; hint = "no outlook profile; never auto-launch (wizard)" } | ConvertTo-Json -Compress
            exit 0
        }
        # 有档案 → 继续走下方 New-Object，由 COM 自动拉起 Outlook（10-29 前的原生行为）
    }

    $outlook = New-Object -ComObject Outlook.Application
    $namespace = $outlook.GetNamespace("MAPI")
    # 在跑但一个账户都没有（首次向导没走完）→ 收件箱永远空，同步只会假成功
    if (@($namespace.Accounts).Count -eq 0) {
        Write-Output @{ error = "OUTLOOK_NO_ACCOUNT"; hint = "outlook has no account" } | ConvertTo-Json -Compress
        exit 0
    }
    $inbox = $namespace.GetDefaultFolder(6)  # olFolderInbox

# ── 免弹窗地址读取：PropertyAccessor 直读 MAPI 属性，不经地址簿 ──
# 杀软未注册/被禁用时 Outlook 无视 ObjectModelGuard=2，凡地址簿访问必弹窗；
# PA 不在防护名单。外部发件人 0x5D02 可能为空 → 三级兜底保证总能拿到地址。
function Get-SenderEmailPA($mail) {
    $v = $null
    try { $v = $mail.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x5D02001F') } catch {}
    if (-not $v) { try { $v = $mail.Sender.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x39FE001F') } catch {} }
    if (-not $v) { try { $v = $mail.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x0C1F001F') } catch {} }
    return [string]$v
}
function Get-RecipientEmailPA($recip) {
    $v = $null
    try { $v = $recip.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x39FE001F') } catch {}
    if (-not $v) { try { $v = $recip.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x3003001F') } catch {} }
    return [string]$v
}
# 未读状态：标准 UnRead 属性（实测 PA proptag 0x0E01000B 并非未读标记——真正未读的邮件也返回 false）。
# UnRead 不在 OOM 保卫属性之列，直读/直写不弹窗（2026-10-26 实机验证无弹窗）。
function Get-UnreadPA($mail) {
    try { return [bool]$mail.UnRead } catch { return $false }
}

    switch ($Mode) {
        "count" {
            # 返回指定日期后的邮件总数（Restrict 原生过滤，逐项快几个量级）
            if ($SinceDate) {
                $since = [DateTime]::Parse($SinceDate)
                $filter = "[ReceivedTime] >= '" + $since.ToString('MM/dd/yyyy HH:mm') + "'"
                $count = $inbox.Items.Restrict($filter).Count
            } else {
                $count = $inbox.Items.Count
            }
            Write-Output @{ total = $count } | ConvertTo-Json -Compress
        }

        "fetch" {
            # 分批拉取邮件信头 + 正文
            $items = $inbox.Items
            $items.Sort("[ReceivedTime]", $true)

            if ($SinceDate) {
                $since = [DateTime]::Parse($SinceDate)
                $items = $items.Restrict("[ReceivedTime] >= '" + $since.ToString('MM/dd/yyyy HH:mm') + "'")
            }
            # ponytail: Skip 仍是顺序走一遍过滤后集合，够用；万封级再改主键游标
            $batch = @($items | Select-Object -Skip $Offset -First $BatchSize)

            foreach ($mail in $batch) {
                $attachmentNames = @()
                $attachmentSizes = @()
                foreach ($att in $mail.Attachments) {
                    $attachmentNames += $att.FileName
                    $attachmentSizes += $att.Size
                }

                $toRecipients = @()
                $ccRecipients = @()
                foreach ($recip in $mail.Recipients) {
                    if ($recip.Type -eq 1) { $toRecipients += (Get-RecipientEmailPA $recip) }
                    elseif ($recip.Type -eq 2) { $ccRecipients += (Get-RecipientEmailPA $recip) }
                }

                $obj = @{
                    entryId = $mail.EntryID
                    subject = $mail.Subject
                    senderName = $mail.SenderName
                    senderEmail = (Get-SenderEmailPA $mail)
                    receivedTime = [int64]([DateTimeOffset]::new($mail.ReceivedTime, [TimeZoneInfo]::Local.GetUtcOffset($mail.ReceivedTime)).ToUnixTimeSeconds())
                    unread = (Get-UnreadPA $mail)
                    body = ''
                    hasAttachments = $mail.Attachments.Count
                    attachmentNames = $attachmentNames
                    attachmentSizes = $attachmentSizes
                    conversationId = $mail.ConversationID
                    conversationIndex = $mail.ConversationIndex
                    toRecipients = $toRecipients
                    ccRecipients = $ccRecipients
                }
                Write-Output (ConvertTo-Json $obj -Compress -Depth 3)
            }
        }

        "fetchbodies" {
            # 窗口内信头+正文，逐封流式输出（单进程，避免逐封 spawn）
            $items = $inbox.Items
            $items.Sort("[ReceivedTime]", $true)
            if ($SinceDate) {
                $since = [DateTime]::Parse($SinceDate)
                $items = $items.Restrict("[ReceivedTime] >= '" + $since.ToString('MM/dd/yyyy HH:mm') + "'")
            }
            # ponytail: Skip 顺序走过滤后集合，够用
            $batch = @($items | Select-Object -Skip $Offset -First $BatchSize)
            foreach ($mail in $batch) {
                $attachmentNames = @()
                foreach ($att in $mail.Attachments) { $attachmentNames += $att.FileName }
                $obj = @{
                    entryId = $mail.EntryID
                    subject = $mail.Subject
                    senderName = $mail.SenderName
                    senderEmail = (Get-SenderEmailPA $mail)
                    receivedTime = [int64]([DateTimeOffset]::new($mail.ReceivedTime, [TimeZoneInfo]::Local.GetUtcOffset($mail.ReceivedTime)).ToUnixTimeSeconds())
                    unread = (Get-UnreadPA $mail)
                    body = $mail.Body
                    hasAttachments = $mail.Attachments.Count
                    attachmentNames = $attachmentNames
                    conversationId = $mail.ConversationID
                }
                [Console]::Out.WriteLine((ConvertTo-Json $obj -Compress -Depth 3))
                [Console]::Out.Flush()
            }
        }

        "watch" {
            # 实时监听新邮件
            Write-Output '{"mode":"watch","status":"listening"}'
            Register-ObjectEvent -InputObject $outlook -EventName "NewMailEx" -MessageData $namespace -Action {
                param($entryId)
                $ns = $Event.MessageData
                $mail = $ns.GetItemFromID($entryId)

                $attachmentNames = @()
                foreach ($att in $mail.Attachments) { $attachmentNames += $att.FileName }

                $toRecipients = @()
                $ccRecipients = @()
                foreach ($recip in $mail.Recipients) {
                    $ra = $null
                    try { $ra = $recip.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x39FE001F') } catch {}
                    if (-not $ra) { try { $ra = $recip.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x3003001F') } catch {} }
                    if ($recip.Type -eq 1) { $toRecipients += [string]$ra }
                    elseif ($recip.Type -eq 2) { $ccRecipients += [string]$ra }
                }
                $obj = @{
                    event = "newmail"
                    entryId = $mail.EntryID
                    subject = $mail.Subject
                    senderName = $mail.SenderName
                    senderEmail = $(
                        $se = $null
                        try { $se = $mail.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x5D02001F') } catch {}
                        if (-not $se) { try { $se = $mail.Sender.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x39FE001F') } catch {} }
                        if (-not $se) { try { $se = $mail.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x0C1F001F') } catch {} }
                        [string]$se
                    )
                    receivedTime = [int64]([DateTimeOffset]::new($mail.ReceivedTime, [TimeZoneInfo]::Local.GetUtcOffset($mail.ReceivedTime)).ToUnixTimeSeconds())
                    unread = [bool]$mail.UnRead
                    body = ''
                    hasAttachments = $mail.Attachments.Count
                    attachmentNames = $attachmentNames
                    conversationId = $mail.ConversationID
                    toRecipients = $toRecipients
                    ccRecipients = $ccRecipients
                }
                [Console]::Out.WriteLine((ConvertTo-Json $obj -Compress -Depth 3))
            }
            # 保持脚本运行
            while ($true) { Start-Sleep -Seconds 1 }
        }

        "detail" {
            # 按 EntryID 实时读全文
            $mail = $namespace.GetItemFromID($EntryId)
            $obj = @{
                entryId = $mail.EntryID
                subject = $mail.Subject
                senderName = $mail.SenderName
                senderEmail = (Get-SenderEmailPA $mail)
                receivedTime = [int64]([DateTimeOffset]::new($mail.ReceivedTime, [TimeZoneInfo]::Local.GetUtcOffset($mail.ReceivedTime)).ToUnixTimeSeconds())
                body = $mail.Body
                htmlBody = $mail.HTMLBody
                hasAttachments = $mail.Attachments.Count
                attachmentNames = @($mail.Attachments | ForEach-Object { $_.FileName })
            }
            Write-Output (ConvertTo-Json $obj -Compress -Depth 3)
        }

        "attachment" {
            # 按索引导出附件（1 起始），或按 ContentId 导出内嵌图（正文 cid: 引用）
            $mail = $namespace.GetItemFromID($EntryId)
            $att = $null
            if ($Cid) {
                $want = ($Cid -replace '^cid:', '').Trim('<', '>').ToLower()
                foreach ($a in $mail.Attachments) {
                    try {
                        $ac = $a.PropertyAccessor.GetProperty('http://schemas.microsoft.com/mapi/proptag/0x3712001F')
                        if ($ac -and ($ac.Trim('<', '>').ToLower() -eq $want)) { $att = $a; break }
                    } catch {}
                }
            } elseif ($AttIndex -gt 0) {
                $att = $mail.Attachments.Item($AttIndex)
            }
            if ($att) {
                $att.SaveAsFile($OutFile)
                Write-Output ('{"status":"saved"}')
            } else {
                Write-Output ('{"error":"attachment not found"}')
            }
        }

        "unreadsync" {
            # 批量刷新未读状态：输出窗口内每封邮件 {entryId, unread}（轻量：只读两个属性）
            # 窗口默认今天 00:00，可用 -SinceDate 指定；用户在 Outlook 里读了邮件，靠它跟上
            $win = [DateTime]::Today
            if ($SinceDate) { $win = [DateTime]::Parse($SinceDate) }
            $items = $inbox.Items.Restrict("[ReceivedTime] >= '" + $win.ToString('MM/dd/yyyy HH:mm') + "'")
            foreach ($mail in @($items)) {
                $obj = @{
                    entryId = $mail.EntryID
                    unread = (Get-UnreadPA $mail)
                }
                Write-Output (ConvertTo-Json $obj -Compress)
            }
        }

        "markread" {
            # 标记已读：标准 UnRead 属性直写（不在 OOM 保卫属性之列，免弹窗）
            $mail = $namespace.GetItemFromID($EntryId)
            $mail.UnRead = $false
            $mail.Save()
            Write-Output '{"ok":true}'
        }

        "send" {
            # 回复邮件
            $mail = $namespace.GetItemFromID($EntryId)
            $reply = $mail.Reply()
            $reply.Body = $args[0]
            $reply.Send()
            Write-Output '{"status":"sent"}'
        }
    }
}
catch {
    $err = @{ error = $_.Exception.Message }
    Write-Output (ConvertTo-Json $err -Compress)
}
