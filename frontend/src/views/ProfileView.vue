<template>
  <div class="profile-page">
    <!-- 页头 -->
    <div class="page-header">
      <div class="avatar-block">
        <div class="avatar">{{ authStore.user?.username?.[0]?.toUpperCase() }}</div>
        <div>
          <div class="username">{{ authStore.user?.username }}</div>
          <div class="badges">
            <span class="badge blue">{{ authStore.user?.email }}</span>
            <span v-if="authStore.user?.role === 'admin'" class="badge gold">Admin</span>
            <span v-else-if="authStore.user?.role === 'eng'" class="badge blue">ENG</span>
            <span class="badge green">已验证</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Tab 切换 -->
    <div class="tabs">
      <button v-for="t in visibleTabs" :key="t.key"
              :class="['tab-btn', { active: activeTab === t.key }]"
              @click="activeTab = t.key">
        {{ t.label }}
      </button>
    </div>

    <!-- ── 个人信息 Tab ── -->
    <div v-if="activeTab === 'info'" class="panel">
      <div class="info-grid">
        <div class="info-item">
          <span class="info-label">用户名</span>
          <span class="info-value">{{ authStore.user?.username }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">邮箱</span>
          <span class="info-value">{{ authStore.user?.email }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">注册时间</span>
          <span class="info-value">{{ fmtDate(authStore.user?.created_at) }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">最后活动</span>
          <span class="info-value">{{ fmtDate(authStore.user?.last_login_at) || '—' }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">存储用量</span>
          <span class="info-value">{{ fmtBytes(authStore.user?.storage_used_bytes) }}</span>
        </div>
      </div>

      <div v-if="authStore.user?.receive_alerts" class="alert-test-section" style="margin: 20px 0; padding: 15px; background: rgba(0,0,0,0.02); border-radius: 8px; border: 1px dashed #ccc; display: flex; align-items: center; justify-content: space-between; gap: 15px;">
        <div>
          <h4 style="margin: 0 0 5px 0;">FTP 告警测试</h4>
          <p style="margin: 0; font-size: 13px; color: #666;">您已拥有接收 FTP 异常报错邮件的权限。可在此处手动发送一封测试邮件。</p>
        </div>
        <button type="button" class="btn-primary" @click="sendTestAlertEmail" :disabled="alertLoading" style="margin-left: 15px; white-space: nowrap;">
          {{ alertLoading ? '发送中...' : '立即发送FTP报错邮件' }}
        </button>
      </div>

      <div class="section-title">修改密码</div>
      <form class="pw-form" @submit.prevent="handleChangePw">
        <div class="field-row">
          <div class="field">
            <label>当前密码</label>
            <input v-model="pwForm.old" type="password" placeholder="请输入当前密码" />
          </div>
          <div class="field">
            <label>新密码</label>
            <input v-model="pwForm.new" type="password" placeholder="至少8位，含字母和数字" />
          </div>
          <div class="field">
            <label>确认新密码</label>
            <input v-model="pwForm.confirm" type="password" placeholder="再次输入新密码" />
          </div>
        </div>
        <div v-if="pwError"   class="msg error">{{ pwError }}</div>
        <div v-if="pwSuccess" class="msg success">{{ pwSuccess }}</div>
        <button type="submit" class="btn-primary" :disabled="pwLoading">
          {{ pwLoading ? '保存中...' : '修改密码' }}
        </button>
      </form>
    </div>

    <!-- ── 分享 Tab ── -->
    <div v-if="activeTab === 'shares'" class="panel">
      <div class="share-sections">
        <div class="share-col">
          <div class="section-title">分享给我的 <span class="count">{{ received.length }}</span></div>
          <div v-if="received.length === 0" class="empty-tip">暂无分享</div>
          <div v-for="s in received" :key="s.id" class="share-card">
            <div class="share-file">📄 {{ s.lot_filename }}</div>
            <div class="share-meta">
              <span>来自 <strong>{{ s.shared_by_username }}</strong></span>
              <span class="tag">{{ daysLeft(s.expires_at) }}</span>
            </div>
            <div v-if="s.message" class="share-msg">{{ s.message }}</div>
          </div>
        </div>

        <div class="share-col">
          <div class="section-title">我分享出去的 <span class="count">{{ sent.length }}</span></div>
          <div v-if="sent.length === 0" class="empty-tip">暂无分享</div>
          <div v-for="s in sent" :key="s.id" class="share-card">
            <div class="share-file">📄 {{ s.lot_filename }}</div>
            <div class="share-meta">
              <span>给 <strong>{{ s.shared_to_username }}</strong></span>
              <span :class="['tag', isExpired(s.expires_at) ? 'expired' : '']">
                {{ isExpired(s.expires_at) ? '已过期' : daysLeft(s.expires_at) }}
              </span>
            </div>
            <button class="btn-revoke" @click="revokeShare(s.id)">撤销</button>
          </div>
        </div>
      </div>
    </div>

    <!-- ── 系统管理 Tab (Admin) ── -->
    <div v-if="activeTab === 'admin'" class="panel">

      <!-- ═══════════════════════════════════════ -->
      <!-- 版本更新卡片                             -->
      <!-- ═══════════════════════════════════════ -->
      <div class="settings-card">
        <div class="settings-card-header" @click="versionExpanded = !versionExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">ℹ️</span>
            <span>版本更新信息</span>
            <span class="badge purple" style="margin-left:8px">{{ versionInfo.version }}</span>
          </div>
          <span class="collapse-arrow">{{ versionExpanded ? '▲' : '▼' }}</span>
        </div>

        <div v-if="versionExpanded" class="settings-card-body">
          <div v-if="authStore.isAdmin" class="form-grid">
            <div class="form-field" style="grid-column: 1/-1;">
              <label>当前版本（{{ versionInfo.version }}）更新日志内容（支持多行输入）</label>
              <textarea
                v-model="versionInfo.content"
                placeholder="请输入版本更新内容，例如新功能介绍、修复说明等..."
                rows="6"
                style="width: 100%; padding: 8px 12px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; font-family: inherit; font-size: 14px; resize: vertical;"
              ></textarea>
            </div>
            <div v-if="versionSaveMsg" :class="['msg', versionSaveMsg.ok ? 'success' : 'error']" style="grid-column: 1/-1; margin-top: 8px;">
              {{ versionSaveMsg.text }}
            </div>
            <div class="action-row" style="grid-column: 1/-1; margin-top: 12px;">
              <button class="btn-primary" :disabled="versionSaving" @click="saveVersion">
                {{ versionSaving ? '保存中...' : '💾 保存版本更新' }}
              </button>
            </div>
          </div>
          <div v-else class="version-viewer">
            <div class="viewer-title" style="font-weight: 600; margin-bottom: 8px; font-size: 14px; color: #475569;">当前版本（{{ versionInfo.version }}）更新日志：</div>
            <pre style="white-space: pre-wrap; font-family: inherit; font-size: 14px; line-height: 1.6; color: #334155; background: #f8fafc; padding: 12px 16px; border-radius: 6px; border: 1px solid #e2e8f0; margin: 0;">{{ versionInfo.content || '暂无更新说明' }}</pre>
          </div>

          <!-- 历史版本更新记录 -->
          <div v-if="authStore.isAdmin && versionInfo.history && versionInfo.history.length > 0" class="version-history-section" style="margin-top: 20px; border-top: 1px dashed #cbd5e1; padding-top: 16px;">
            <div class="history-title" style="font-weight: 600; margin-bottom: 12px; font-size: 14px; color: #1e293b; display: flex; align-items: center;">
              <span>📜 历史版本更新记录</span>
            </div>
            <div class="history-list" style="display: flex; flex-direction: column; gap: 10px;">
              <div v-for="item in versionInfo.history" :key="item.version" class="history-item" style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 14px;">
                <div class="history-item-header" style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                  <span class="badge purple" style="font-size: 11px; font-weight: 600; background: #f5f3ff; color: #7c3aed; padding: 2px 6px; border-radius: 4px;">{{ item.version }}</span>
                  <span class="history-date" style="font-size: 11px; color: #94a3b8;">{{ item.updated_at }}</span>
                </div>
                <pre style="white-space: pre-wrap; font-family: inherit; font-size: 13px; line-height: 1.5; color: #475569; margin: 0; padding: 0; background: none; border: none;">{{ item.content || '无更新说明' }}</pre>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- 时区设置卡片                             -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin" class="settings-card">
        <div class="settings-card-header" @click="tzExpanded = !tzExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">🌐</span>
            <span>系统时区</span>
            <span class="badge blue" style="margin-left:8px">{{ timezoneStore.timezone }}</span>
          </div>
          <span class="collapse-arrow">{{ tzExpanded ? '▲' : '▼' }}</span>
        </div>
        <div v-if="tzExpanded" class="settings-card-body">
          <div class="tz-info-row">
            <span class="tz-info-text">🖥️ 浏览器时区：<strong>{{ browserTz }}</strong></span>
            <button class="btn-sm" @click="resetTzToBrowser">↩ 还原浏览器时区</button>
          </div>
          <div class="form-grid" style="margin-top:12px">
            <div class="form-field" style="grid-column:1/-1">
              <label>选择时区</label>
              <select v-model="tzSelected" class="tz-select">
                <option v-for="tz in tzList" :key="tz.value" :value="tz.value">{{ tz.label }}</option>
              </select>
            </div>
            <div class="form-field" style="grid-column:1/-1">
              <label>自定义 IANA 时区（如 America/Chicago）</label>
              <input v-model="tzCustom" placeholder="留空则使用上方下拉选择" class="tz-custom-input" />
            </div>
          </div>
          <div class="tz-preview" v-if="tzPreview">
            ⏱ 当前时刻预览：<strong>{{ tzPreview }}</strong>
          </div>
          <div v-if="tzSaveMsg" :class="['msg', tzSaveMsg.ok ? 'success' : 'error']" style="margin-top:8px">{{ tzSaveMsg.text }}</div>
          <div class="action-row" style="margin-top:12px">
            <button class="btn-primary" @click="saveTz">💾 保存时区设置</button>
          </div>
          <div class="tz-hint">时区设置保存在本地浏览器，仅影响当前设备的时间显示（上传时间、日志时间等均按此时区展示）。</div>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- 邮箱配置卡片                             -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin" class="settings-card">
        <div class="settings-card-header" @click="smtpExpanded = !smtpExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">📧</span>
            <span>邮箱配置</span>
            <span v-if="smtpConfigured" class="badge green" style="margin-left:8px">已绑定</span>
            <span v-else class="badge gray" style="margin-left:8px">未配置</span>
          </div>
          <span class="collapse-arrow">{{ smtpExpanded ? '▲' : '▼' }}</span>
        </div>

        <div v-if="smtpExpanded" class="settings-card-body">
          <!-- 邮箱类型快选 -->
          <div class="quick-select-row">
            <span class="quick-label">快速选择：</span>
            <button v-for="preset in emailPresets" :key="preset.label"
              :class="['preset-btn', smtpForm.smtp_host === preset.host ? 'active' : '']"
              @click="applyPreset(preset)">
              {{ preset.label }}
            </button>
          </div>

          <div class="form-grid">
            <div class="form-field">
              <label>账号（邮箱地址）</label>
              <input v-model="smtpForm.smtp_user" placeholder="如 example@qq.com" />
            </div>
            <div class="form-field">
              <label>密码 / 授权码</label>
              <input v-model="smtpForm.smtp_password" type="password" placeholder="QQ/163请使用授权码" />
            </div>
            <div class="form-field">
              <label>SMTP 服务器</label>
              <input v-model="smtpForm.smtp_host" placeholder="如 smtp.qq.com" />
            </div>
            <div class="form-field">
              <label>端口</label>
              <input v-model.number="smtpForm.smtp_port" type="number" placeholder="465" />
            </div>
            <div class="form-field">
              <label>发件人名称（选填）</label>
              <input v-model="smtpForm.smtp_from" placeholder="留空则使用账号地址" />
            </div>
            <div class="form-field form-field-inline">
              <label>连接方式</label>
              <div class="toggle-row">
                <label class="toggle-label">
                  <input type="radio" v-model="smtpForm.smtp_ssl" :value="true" /> SSL（端口465）
                </label>
                <label class="toggle-label">
                  <input type="radio" v-model="smtpForm.smtp_ssl" :value="false" /> STARTTLS（端口587）
                </label>
              </div>
            </div>
          </div>

          <div v-if="smtpSaveMsg" :class="['msg', smtpSaveMsg.ok ? 'success' : 'error']">
            {{ smtpSaveMsg.text }}
          </div>

          <div class="action-row">
            <button class="btn-primary" @click="saveSmtp" :disabled="smtpSaving">
              {{ smtpSaving ? '保存中...' : '💾 保存配置' }}
            </button>
          </div>

          <!-- 测试邮件 -->
          <div class="test-row">
            <div class="test-label">发送测试邮件：</div>
            <input v-model="smtpTestEmail" placeholder="输入收件人邮箱" class="test-input" />
            <button class="btn-test" @click="sendTestEmail" :disabled="smtpTesting">
              {{ smtpTesting ? '发送中...' : '📤 发送测试' }}
            </button>
          </div>
          <div v-if="smtpTestMsg" :class="['msg', smtpTestMsg.ok ? 'success' : 'error']">
            {{ smtpTestMsg.text }}
          </div>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- OSAT / FTP 配置卡片                      -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin || authStore.isEng" class="settings-card">
        <div class="settings-card-header" @click="osatExpanded = !osatExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">🖥</span>
            <span>OSAT / FTP 配置</span>
            <span class="badge blue" style="margin-left:8px">{{ osatList.length }} 个</span>
          </div>
          <span class="collapse-arrow">{{ osatExpanded ? '▲' : '▼' }}</span>
        </div>

        <div v-if="osatExpanded" class="settings-card-body">
          <div class="action-row">
            <button class="btn-primary" @click="openOsatModal(null)">+ 新增 OSAT</button>
          </div>

          <!-- OSAT 列表 -->
          <div v-if="osatList.length === 0" class="empty-tip">暂无 OSAT 配置，点击「新增」添加</div>
          <div v-for="osat in osatList" :key="osat.id" class="osat-card">
            <div class="osat-card-header">
              <div class="osat-title-line">
                <div class="osat-name-row">
                  <span class="osat-name">{{ osat.name }}</span>
                  <span :class="['badge', osat.enabled ? 'green' : 'gray']">
                    {{ osat.enabled ? '● 已启用' : '○ 已停用' }}
                  </span>
                </div>
                <div class="osat-actions">
                  <button class="btn-sm" @click="openOsatModal(osat)">✏ 编辑</button>
                  <button class="btn-sm btn-green" @click="testOsatFtp(osat)" :disabled="osat._testing">
                    {{ osat._testing ? '测试中...' : '🔗 测试连接' }}
                  </button>
                  <button :class="['btn-sm', osat.enabled ? 'btn-warn' : 'btn-purple']" @click="toggleOsatStatus(osat)" :disabled="osat._running">
                    {{ osat._running ? '处理中...' : (osat.enabled ? '⏹ 停止' : '▶ 启用') }}
                  </button>
                  <button class="btn-sm btn-warn" @click="deleteOsat(osat)">🗑 删除</button>
                </div>
              </div>
              <div class="osat-meta">
                <span>🌐 [{{ (osat.protocol || 'ftp').toUpperCase() }}] {{ osat.ftp_host }}:{{ osat.ftp_port }}</span>
                <span>👤 {{ osat.ftp_user }}</span>
                <span>🔐 {{ osat.protocol === 'sftp' ? 'SFTP 加密' : formatFtpEncryption(osat.ftp_encryption) }}</span>
                <span>📁 Data: {{ osat.ftp_remote_dir }}</span>
                <span>📄 Summary: {{ osat.ftp_summary_dir || '-' }}</span>
                <span>🕐 {{ osat.schedule_start }} ~ {{ osat.schedule_end }}</span>
                <span class="badge blue">类型: {{ osat.data_type }}</span>
              </div>
            </div>
            <div v-if="osat._msg" :class="['msg', osat._msg.ok ? 'success' : 'error']" style="margin-top:6px">
              {{ osat._msg.text }}
            </div>
          </div>

        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- FTP 上传日志卡片                         -->
      <!-- ═══════════════════════════════════════ -->
      <div class="settings-card">
        <div class="settings-card-header" @click="ftpLogExpanded = !ftpLogExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">📋</span>
            <span>{{ (authStore.isAdmin || authStore.isEng) ? 'FTP 上传日志' : '手动上传日志' }}</span>
            <span class="badge blue" style="margin-left:8px">
              {{ activeLogSubTab === 'ftp' ? logTotal + ' 条' : manualLogTotal + ' 条' }}
            </span>
          </div>
          <span class="collapse-arrow">{{ ftpLogExpanded ? '▲' : '▼' }}</span>
        </div>

        <div v-if="ftpLogExpanded" class="settings-card-body">
          <!-- sub-tabs (only for admin/eng) -->
          <div v-if="authStore.isAdmin || authStore.isEng" class="quick-select-row" style="margin-bottom: 16px;">
            <button :class="['preset-btn', activeLogSubTab === 'ftp' ? 'active' : '']" @click="activeLogSubTab = 'ftp'">
              📋 FTP 自动上传日志
            </button>
            <button :class="['preset-btn', activeLogSubTab === 'manual' ? 'active' : '']" @click="activeLogSubTab = 'manual'">
              📤 ENG_日志
            </button>
            <button :class="['preset-btn', activeLogSubTab === 'summary' ? 'active' : '']" @click="activeLogSubTab = 'summary'">
              📊 FTP 日志汇总
            </button>
            <button :class="['preset-btn', activeLogSubTab === 'search' ? 'active' : '']" @click="activeLogSubTab = 'search'; loadSnapshot48hSummary()">
              🔍 FTP 全量快照检索
            </button>
          </div>

          <!-- FTP 自动上传日志 content -->
          <template v-if="activeLogSubTab === 'ftp' && (authStore.isAdmin || authStore.isEng)">
            <div class="log-filter-row">
              <select v-model="logFilterOsat" @change="loadFtpLogs" class="filter-select-sm">
                <option value="">全部 OSAT</option>
                <option v-for="o in osatList" :key="o.id" :value="o.id">{{ o.name }}</option>
              </select>
              <select v-model="logFilterStatus" @change="loadFtpLogs" class="filter-select-sm">
                <option value="">全部状态</option>
                <option value="success">✅ 成功</option>
                <option value="failed">❌ 失效</option>
                <option value="manual skip">⏭️ manual skip</option>
                <option value="skipped">⏭️ Skipped</option>
                <option value="downing">⏳ downing</option>
                <option value="pending">⏳ Pending</option>
                <option value="processing">⏳ Processing</option>
              </select>
              <button class="btn-sm" @click="loadFtpLogs">🔄 刷新</button>
              <button class="btn-sm" @click="handleProcessExistingLocal" :disabled="processingExistingLocal" style="margin-left: auto; background-color: #3b82f6; border-color: #2563eb; color: white;">
                ⚙️ {{ processingExistingLocal ? '处理中...' : '处理现有本地文件' }}
              </button>
              <button class="btn-sm" @click="handleRetryAllFailed" :disabled="retryingAllFailed" style="margin-left: 8px; background-color: #f59e0b; border-color: #d97706; color: white;">
                🔁 {{ retryingAllFailed ? '重试中...' : '重试所有失效数据' }}
              </button>
              <button class="btn-sm btn-warn" @click="loadStuckFiles" style="margin-left: 8px;">
                ⚠ 查看卡住文件 <span v-if="stuckFiles.length > 0" class="stuck-badge">{{ stuckFiles.length }}</span>
              </button>
            </div>

            <!-- Stuck files panel -->
            <div v-if="stuckPanelVisible" class="stuck-panel">
              <div class="stuck-panel-header">
                <span>⚠ 失败超过 {{ stuckMaxRetries }} 次、被跳过的文件（共 {{ stuckFiles.length }} 个）</span>
                <div class="stuck-panel-actions">
                  <button class="btn-sm btn-green" @click="retryAllStuck" :disabled="stuckRetrying"
                    v-if="stuckFiles.length > 0">
                    {{ stuckRetrying ? '重置中...' : '🔁 全部重试' }}
                  </button>
                  <button class="btn-sm" @click="stuckPanelVisible = false">关闭</button>
                </div>
              </div>
              <div v-if="stuckFiles.length === 0" class="empty-tip" style="margin:12px 0">没有卡住的文件 🎉</div>
              <table v-else class="log-table" style="margin-top:8px">
                <colgroup>
                  <col style="width:135px" />
                  <col />
                  <col style="width:60px" />
                  <col style="width:150px" />
                  <col style="width:220px" />
                  <col style="width:80px" />
                </colgroup>
                <thead>
                  <tr>
                    <th>OSAT</th>
                    <th>文件名</th>
                    <th>失败次数</th>
                    <th>最后尝试</th>
                    <th>最后错误</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="f in stuckFiles" :key="f.remote_path">
                    <td><span class="osat-tag">{{ f.osat_name || '—' }}</span></td>
                    <td class="log-path" :title="f.remote_path">{{ f.filename }}</td>
                    <td style="text-align:center"><span class="badge red">{{ f.fail_count }}</span></td>
                    <td>{{ fmtDate(f.last_attempt) }}</td>
                    <td class="log-error" :title="f.last_error">{{ f.last_error || '—' }}</td>
                    <td>
                      <button class="btn-sm btn-green" @click="retryOneStuck(f)" :disabled="f._retrying">
                        {{ f._retrying ? '...' : '🔁 重试' }}
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div v-if="stuckMsg" :class="['msg', stuckMsg.ok ? 'success' : 'error']" style="margin-top:8px">
                {{ stuckMsg.text }}
              </div>
            </div>

            <div v-if="logsLoading" class="loading">加载中...</div>
            <div v-else-if="ftpLogs.length === 0" class="empty-tip">暂无上传日志</div>
            <table v-else class="log-table">
              <colgroup>
                <col style="width:120px" />
                <col />
                <col style="width:195px" />
                <col style="width:100px" />
                <col style="width:150px" />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th>OSAT</th>
                  <th>文件名</th>
                  <th>状态</th>
                  <th>大小</th>
                  <th>时间</th>
                  <th>备注</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="log in ftpLogs" :key="log.id">
                  <td><span class="osat-tag">{{ log.osat_name || '—' }}</span></td>
                  <td class="log-path" :title="log.remote_path">{{ log.filename || log.remote_path }}</td>
                  <td>
                    <span v-if="log.status === 'success'" class="badge green">✅ 成功</span>
                    <div v-else-if="log.status === 'failed'" style="display: inline-flex; align-items: center; gap: 6px; flex-wrap: nowrap; white-space: nowrap;">
                      <span class="badge red">❌ 失效</span>
                      <button @click="retryFtpLog(log.id)" class="btn-sm btn-retry" style="padding: 2px 6px; font-size: 11px; cursor: pointer; border-radius: 4px; border: 1px solid #dcdfe6; background: #fff;">重试</button>
                      <button @click="skipFtpLog(log.id)" class="btn-sm btn-skip" style="padding: 2px 6px; font-size: 11px; cursor: pointer; border-radius: 4px; border: 1px solid #e6a23c; background: #fff; color: #e6a23c;">Skip</button>
                      <button @click="downloadRawFtpLog(log)" :disabled="log._downloading" class="btn-sm btn-down" style="padding: 2px 6px; font-size: 11px; cursor: pointer; border-radius: 4px; border: 1px solid #3b82f6; background: #fff; color: #3b82f6;">{{ log._downloading ? 'downing...' : 'down' }}</button>
                    </div>
                    <span v-else-if="log.status === 'manual skip'" class="badge orange">⏭️ manual skip</span>
                    <span v-else-if="log.status === 'skipped'" class="badge orange">⏭️ Skipped</span>
                    <span v-else-if="log.status === 'downing'" class="badge blue">⏳ downing</span>
                    <span v-else-if="log.status === 'pending'" class="badge gray">⏳ Pending</span>
                    <span v-else-if="log.status === 'processing'" class="badge purple">⏳ Processing</span>
                    <span v-else class="badge blue">⏳ {{ log.status }}</span>
                  </td>
                  <td>{{ log.file_size ? fmtBytes(log.file_size) : '—' }}</td>
                  <td>{{ fmtDate(log.uploaded_at) }}</td>
                  <td class="log-error">{{ log.error_msg || (log.lot_id_created ? `Lot#${log.lot_id_created}` : '—') }}</td>
                </tr>
              </tbody>
            </table>

            <!-- FTP pagination -->
            <div v-if="logTotal > logPageSize" class="log-pagination">
              <button :disabled="logPage === 1" @click="logPage--; loadFtpLogs()" class="btn-sm">上一页</button>
              <span>第 {{ logPage }} 页 / 共 {{ Math.ceil(logTotal / logPageSize) }} 页</span>
              <button :disabled="logPage * logPageSize >= logTotal" @click="logPage++; loadFtpLogs()" class="btn-sm">下一页</button>
            </div>
          </template>

<!-- ENG_上传日志 content (manual uploads) -->
          <template v-if="activeLogSubTab === 'manual' || (!authStore.isAdmin && !authStore.isEng)">
            <div class="log-filter-row">
              <select v-model="manualLogFilterType" @change="loadManualLogs" class="filter-select-sm">
                <option value="">全部类型</option>
                <option value="data">📁 数据</option>
                <option value="program">🚀 程序</option>
              </select>
              <select v-model="manualLogFilterStatus" @change="loadManualLogs" class="filter-select-sm">
                <option value="">全部状态</option>
                <option value="success">✅ 成功</option>
                <option value="failed">❌ 失败</option>
                <option value="processing">⏳ 处理中</option>
                <option value="deleted">🗑 已删除</option>
              </select>
              <select v-if="authStore.isAdmin || authStore.isEng" v-model="manualLogFilterOperator" @change="loadManualLogs" class="filter-select-sm">
                <option value="">全部 Operator</option>
                <option v-for="op in manualOperators" :key="op" :value="op">{{ op }}</option>
              </select>
              <button class="btn-sm" @click="loadManualLogs">🔄 刷新</button>
            </div>

            <div v-if="manualLogsLoading" class="loading">加载中...</div>
            <div v-else-if="manualLogs.length === 0" class="empty-tip">暂无手动上传日志</div>
            <table v-else class="log-table">
              <colgroup>
                <col style="width:70px" />
                <col />
                <col style="width:195px" />
                <col style="width:120px" />
                <col style="width:150px" />
                <col v-if="authStore.isAdmin || authStore.isEng" style="width:120px" />
              </colgroup>
              <thead>
                <tr>
                  <th>类型</th>
                  <th>文件名</th>
                  <th>状态</th>
                  <th>大小</th>
                  <th>时间</th>
                  <th v-if="authStore.isAdmin || authStore.isEng">Operator</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="log in manualLogs" :key="log.upload_type + '-' + log.id">
                  <td>
                    <span :class="['badge', log.upload_type === 'program' ? 'purple' : 'blue']">
                      {{ log.upload_type === 'program' ? '程序' : '数据' }}
                    </span>
                  </td>
                  <td class="log-path" :title="log.filename">{{ log.filename }}</td>
                  <td>
                    <span v-if="log.status === 'success'" class="badge green">✅ 成功</span>
                    <div v-else-if="log.status === 'failed'" style="display: inline-flex; align-items: center; gap: 6px; flex-wrap: nowrap; white-space: nowrap;">
                      <span class="badge red" :title="log.error_msg">❌ 失败</span>
                      <button @click="retryManualLog(log)" :disabled="log._retrying" class="btn-sm btn-retry" style="padding: 2px 6px; font-size: 11px; cursor: pointer; border-radius: 4px; border: 1px solid #dcdfe6; background: #fff;">{{ log._retrying ? '重试中...' : '重试' }}</button>
                      <button @click="downloadManualLog(log)" :disabled="log._downloading" class="btn-sm btn-down" style="padding: 2px 6px; font-size: 11px; cursor: pointer; border-radius: 4px; border: 1px solid #3b82f6; background: #fff; color: #3b82f6;">{{ log._downloading ? 'downing...' : '下载' }}</button>
                    </div>
                    <span v-else-if="log.status === 'deleted'" class="badge gray">🗑 已删除</span>
                    <span v-else class="badge blue">⏳ 处理中</span>
                    <div v-if="log.status === 'failed' && log.error_msg" class="log-error" :title="log.error_msg" style="margin-top:4px">
                      {{ log.error_msg }}
                    </div>
                  </td>
                  <td>{{ log.file_size ? fmtBytes(log.file_size) : '—' }}</td>
                  <td>{{ fmtDate(log.upload_date) }}</td>
                  <td v-if="authStore.isAdmin || authStore.isEng">{{ log.uploader_name || '—' }}</td>
                </tr>
              </tbody>
            </table>

            <!-- Manual pagination -->
            <div v-if="manualLogTotal > manualLogPageSize" class="log-pagination">
              <button :disabled="manualLogPage === 1" @click="manualLogPage--; loadManualLogs()" class="btn-sm">上一页</button>
              <span>第 {{ manualLogPage }} 页 / 共 {{ Math.ceil(manualLogTotal / manualLogPageSize) }} 页</span>
              <button :disabled="manualLogPage * manualLogPageSize >= manualLogTotal" @click="manualLogPage++; loadManualLogs()" class="btn-sm">下一页</button>
            </div>
          </template>

          <!-- FTP 日志汇总 content -->
          <template v-if="activeLogSubTab === 'summary' && (authStore.isAdmin || authStore.isEng)">
            <div class="log-filter-row">
              <button class="btn-sm" @click="loadDailySummary">🔄 刷新</button>
            </div>

            <div v-if="summaryLoading" class="loading">加载中...</div>
            <div v-else-if="summaryRows.length === 0" class="empty-tip">暂无汇总数据</div>
            <table v-else class="log-table">
              <thead>
                <tr>
                  <th style="width: 150px;">日期</th>
                  <th v-for="o in summaryOsats" :key="o.id">{{ o.name }}</th>
                </tr>
              </thead>
              <tbody>
                <!-- 置顶全量 Total 行 -->
                <tr v-if="totalSummaryRow" style="background-color: #f8fafc; font-weight: 600;">
                  <td style="font-weight: 700; color: #0f172a;">历史总计</td>
                  <td v-for="o in summaryOsats" :key="o.id">
                    <span v-if="totalSummaryRow.stats[o.id]">
                      <span style="color: #16a34a; font-weight: 600;" title="data_pass">{{ totalSummaryRow.stats[o.id].data_pass ?? totalSummaryRow.stats[o.id].success ?? 0 }}</span>
                      <span style="color: #64748b;">/</span>
                      <span style="color: #059669; font-weight: 600;" title="summary_pass">{{ totalSummaryRow.stats[o.id].summary_pass ?? 0 }}</span>
                      <span style="color: #64748b;">/</span>
                      <span :style="{ color: totalSummaryRow.stats[o.id].failed > 0 ? '#dc2626' : '#64748b', fontWeight: totalSummaryRow.stats[o.id].failed > 0 ? '600' : 'normal' }" title="fail">
                        {{ totalSummaryRow.stats[o.id].failed }}
                      </span>
                    </span>
                    <span v-else style="color: #cbd5e1;">—</span>
                  </td>
                </tr>
                <!-- 分页渲染每日更新行（每页 14 行，即 2 周历史记录） -->
                <tr v-for="row in paginatedDailySummaryRows" :key="row.date">
                  <td style="font-weight: 500;">{{ row.date }}</td>
                  <td v-for="o in summaryOsats" :key="o.id">
                    <span v-if="row.stats[o.id]">
                      <span style="color: #16a34a; font-weight: 600;" title="data_pass">{{ row.stats[o.id].data_pass ?? row.stats[o.id].success ?? 0 }}</span>
                      <span style="color: #64748b;">/</span>
                      <span style="color: #059669; font-weight: 600;" title="summary_pass">{{ row.stats[o.id].summary_pass ?? 0 }}</span>
                      <span style="color: #64748b;">/</span>
                      <span :style="{ color: row.stats[o.id].failed > 0 ? '#dc2626' : '#64748b', fontWeight: row.stats[o.id].failed > 0 ? '600' : 'normal' }" title="fail">
                        {{ row.stats[o.id].failed }}
                      </span>
                      <template v-if="row.stats[o.id].total !== undefined">
                        <span style="color: #64748b;">/</span>
                        <span style="color: #0284c7; font-weight: 600;" title="total">{{ row.stats[o.id].total }}</span>
                      </template>
                    </span>
                    <span v-else style="color: #cbd5e1;">—</span>
                  </td>
                </tr>
              </tbody>
            </table>

            <!-- Summary 分页工具栏 (每页 14 行) -->
            <div v-if="dailySummaryRows.length > summaryPageSize" class="log-pagination" style="margin-top: 16px;">
              <button :disabled="summaryPage === 1" @click="summaryPage--" class="btn-sm">上一页</button>
              <span>第 {{ summaryPage }} 页 / 共 {{ Math.ceil(dailySummaryRows.length / summaryPageSize) }} 页 (共 {{ dailySummaryRows.length }} 天记录)</span>
              <button :disabled="summaryPage * summaryPageSize >= dailySummaryRows.length" @click="summaryPage++" class="btn-sm">下一页</button>
            </div>
          </template>

          <!-- 🔍 FTP 全量快照检索 content (位于 FTP 日志汇总右侧) -->
          <template v-if="activeLogSubTab === 'search' && (authStore.isAdmin || authStore.isEng)">
            <div class="log-filter-row" style="margin-bottom:12px;">
              <select v-model="snapshotFilterOsat" @change="snapshotPage = 1; loadSnapshotSearch()" class="filter-select-sm">
                <option value="">全部 OSAT</option>
                <option v-for="o in osatList" :key="o.id" :value="o.id">{{ o.name }}</option>
              </select>
              <select v-model="snapshotFilterStatus" @change="snapshotPage = 1; loadSnapshotSearch()" class="filter-select-sm">
                <option value="">全部状态</option>
                <option value="success">✅ 成功入库/处理</option>
                <option value="failed">❌ 失败/异常</option>
                <option value="manual skip">⏭️ manual skip</option>
                <option value="pending">⏳ 排队/待处理</option>
                <option value="scanned">🔍 快照未下载</option>
                <option value="ignored">⚪ ignore</option>
              </select>
              <input 
                v-model="snapshotSearchQuery" 
                @input="onSnapshotSearchInput" 
                placeholder="🔍 实时输入 LOT 号 (如 KD06437_W14)、文件名或 FTP 路径..." 
                class="filter-input-sm" 
                style="width:350px;padding:5px 10px;border-radius:6px;border:1px solid #cbd5e1;outline:none;font-size:13px;" 
              />
              <button class="btn-sm" @click="resetSnapshotSearch">🔄 重置</button>
              <button 
                type="button" 
                class="btn-sm" 
                :style="{
                  marginTop: '0 !important',
                  marginLeft: '5em',
                  background: snapshotScanning ? '#dc2626' : '#3b82f6',
                  color: 'white',
                  border: '1px solid ' + (snapshotScanning ? '#dc2626' : '#3b82f6'),
                  fontSize: '13px',
                  padding: '5px 12px',
                  height: '31px',
                  lineHeight: '1',
                  boxSizing: 'border-box',
                  display: 'inline-flex',
                  alignItems: 'center',
                  borderRadius: '6px',
                  cursor: snapshotScanning ? 'not-allowed' : 'pointer',
                  fontWeight: '600'
                }" 
                @click="triggerSnapshotScan" 
                :disabled="snapshotScanning"
              >
                {{ snapshotScanning ? `⏳ 扫描中 (${currentScanProgress}%)...` : '📡 快照扫描' }}
              </button>
            </div>

            <div class="log-table-wrapper" style="margin-top: 12px;">
              <!-- 1. 加载中状态 -->
              <div v-if="snapshotLoading" class="loading-state" style="padding:24px;text-align:center;color:#64748b;">⏳ 正在检索全量 FTP 扫描快照...</div>

              <!-- 2. 默认视图（无搜索/筛选条件）：显示近48小时快照扫描记录摘要 (无边框精简排版) -->
              <div v-else-if="!snapshotSearchQuery.trim() && !snapshotFilterOsat && !snapshotFilterStatus" class="snapshot-summary-box" style="background:transparent; border:none; padding:8px 0; margin-top:8px;">
                <div v-if="snapshot48hLoading" class="loading-state" style="padding:12px 0;text-align:center;color:#64748b;">⏳ 正在加载近48小时快照记录...</div>
                <div v-else-if="snapshot48hSummary" style="display:flex; flex-direction:column; gap:6px;">
                  <div v-if="snapshot48hSummary.last_restart_time" style="display:flex; align-items:center; gap:6px; font-size:13px; color:#475569; padding:2px 0; margin-bottom:4px;">
                    <span>🔄 系统重启：</span>
                    <span style="font-weight:600; color:#1e293b;">{{ snapshot48hSummary.last_restart_time }} 该系统重启</span>
                  </div>
                  <div v-for="(sess, idx) in (snapshot48hSummary.sessions || [snapshot48hSummary])" :key="idx" class="snapshot-session-row">
                    <div class="sess-col sess-mode">
                      <span :class="['badge', sess.status === 'running' ? 'red' : (isManualMode(sess.mode) ? 'gold' : 'purple')]">
                        [{{ formatScanMode(sess.mode) }}]
                      </span>
                    </div>

                    <div class="sess-col sess-time">
                      <span>{{ sess.start_time || '-' }}</span>
                    </div>

                    <template v-if="sess.status === 'running'">
                      <div class="sess-col sess-running">
                        进行中 (进度: {{ sess.progress_pct || 10 }}%)
                      </div>
                    </template>
                    <template v-else>
                      <div class="sess-col sess-duration">
                        历时<b>{{ sess.duration_minutes || 0 }}</b>分钟
                      </div>
                      <div class="sess-col sess-count">
                        增<b>{{ sess.total_new_files || 0 }}</b>
                      </div>
                      <div class="sess-col sess-osats">
                        <div 
                          v-for="item in parseOsatText(sess.osat_text)" 
                          :key="item.name" 
                          :class="['osat-chip', { active: item.count > 0 }]"
                        >
                          <span class="chip-name">{{ item.name }}:</span>
                          <span class="chip-count">{{ item.count }}</span>
                        </div>
                      </div>
                    </template>
                  </div>
                </div>
              </div>

              <!-- 3. 无匹配搜索结果 -->
              <div v-else-if="!snapshotItems.length" class="empty-tip" style="padding:40px 24px;text-align:center;color:#64748b;background:#fff;border-radius:8px;margin-top:12px;box-shadow:0 1px 3px rgba(0,0,0,0.05);">
                <div style="font-size:32px;margin-bottom:8px;">🔍</div>
                <div style="font-size:14px;font-weight:500;color:#334155;">未找到匹配的 FTP 搜索记录</div>
              </div>
              <table v-else class="log-table" style="width:100%;table-layout:fixed;">
                <colgroup>
                  <col style="width:90px;" />
                  <col style="min-width:360px;" />
                  <col style="width:180px;" />
                  <col style="width:80px;" />
                  <col style="width:135px;" />
                  <col style="width:105px;" />
                  <col style="width:110px;" />
                </colgroup>
                <thead>
                  <tr>
                    <th style="width:90px;white-space:nowrap;">OSAT</th>
                    <th style="white-space:nowrap;resize:horizontal;overflow:auto;display:block;min-width:360px;cursor:col-resize;" title="可拖拽右下角或右侧边缘自由调整宽度">
                      ↔ 文件名 (可拖拽拉宽)
                    </th>
                    <th style="width:180px;white-space:nowrap;">FTP 远程路径</th>
                    <th style="width:80px;white-space:nowrap;text-align:center;">大小</th>
                    <th style="width:135px;white-space:nowrap;text-align:center;">时间</th>
                    <th style="width:105px;white-space:nowrap;text-align:center;">状态</th>
                    <th style="width:110px;white-space:nowrap;text-align:center;">关联 Lot</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in snapshotItems" :key="item.id">
                    <td style="white-space:nowrap;"><span class="osat-tag">{{ item.osat_name || 'OSAT-' + item.osat_id }}</span></td>
                    <td style="font-family:monospace;font-weight:600;color:#1e293b;word-break:break-all;white-space:normal;overflow-wrap:anywhere;">
                      {{ item.filename || item.remote_path.split('/').pop() }}
                    </td>
                    <td class="log-path" style="max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" :title="item.remote_path">
                      {{ item.remote_path }}
                    </td>
                    <td style="text-align:center;white-space:nowrap;">{{ item.file_size ? fmtBytes(item.file_size) : '—' }}</td>
                    <td style="text-align:center;white-space:nowrap;font-size:12px;color:#64748b;">{{ fmtDate(item.uploaded_at) }}</td>
                    <td style="text-align:center;white-space:nowrap;">
                      <span v-if="item.status === 'success'" class="badge green">✅ 成功</span>
                      <span v-else-if="item.status === 'failed'" class="badge red" :title="item.error_msg">❌ 失败</span>
                      <span v-else-if="item.status === 'manual skip'" class="badge orange">⏭️ manual skip</span>
                      <span v-else-if="item.status === 'scanned'" class="badge blue">🔍 快照未下载</span>
                      <span v-else-if="item.status === 'ignored' || item.status === 'ignore'" class="badge gray">⚪ ignore</span>
                      <span v-else class="badge gray">⏳ {{ item.status }}</span>
                    </td>
                    <td style="text-align:center;white-space:nowrap;">
                      <RouterLink v-if="item.lot_id_created" :to="`/lot/${item.lot_id_created}`" class="btn-sm" style="text-decoration:none;padding:2px 8px;font-size:11px;" target="_blank">
                        查看 Lot#{{ item.lot_id_created }}
                      </RouterLink>
                      <span v-else-if="item.status === 'skipped'" style="color:#94a3b8;font-size:12px;">已跳过/Del</span>
                      <span v-else style="color:#94a3b8;font-size:12px;">—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <!-- 分页栏 -->
            <div v-if="snapshotTotal > snapshotPageSize" class="log-pagination" style="margin-top: 16px;">
              <button :disabled="snapshotPage === 1" @click="snapshotPage--; loadSnapshotSearch()" class="btn-sm">上一页</button>
              <span>第 {{ snapshotPage }} 页 / 共 {{ Math.ceil(snapshotTotal / snapshotPageSize) }} 页 (共 {{ snapshotTotal }} 条)</span>
              <button :disabled="snapshotPage * snapshotPageSize >= snapshotTotal" @click="snapshotPage++; loadSnapshotSearch()" class="btn-sm">下一页</button>
            </div>
          </template>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- 用户管理                                 -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin" class="settings-card">
        <div class="settings-card-header" @click="userMgmtExpanded = !userMgmtExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">👥</span>
            <span>用户管理</span>
            <span class="badge blue" style="margin-left: 10px; font-weight: 600; font-size: 12px; padding: 3px 10px; border-radius: 12px;">注册：{{ userList.length }}</span>
            <span class="badge green" style="margin-left: 6px; font-weight: 600; font-size: 12px; padding: 3px 10px; border-radius: 12px;">当日：{{ dailyActiveCount }}</span>
          </div>
          <div class="header-actions" @click.stop v-if="userMgmtExpanded">
            <button type="button" class="mgmt-btn mgmt-btn-primary" @click="openCreateUserModal">➕ 新增用户</button>
            <button type="button" class="mgmt-btn mgmt-btn-import" @click="triggerImportFile">📥 导入用户</button>
            <button type="button" class="mgmt-btn mgmt-btn-export" @click="exportUsers">📤 导出用户</button>
            <input type="file" ref="importFileInput" accept=".json" @change="handleImportFile" style="display:none" />
          </div>
          <span class="collapse-arrow">{{ userMgmtExpanded ? '▲' : '▼' }}</span>
        </div>
        <div v-if="userMgmtExpanded" class="settings-card-body">
          <div v-if="adminLoading" class="loading">加载中...</div>
          <table v-else class="user-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>用户名</th>
                <th>邮箱</th>
                <th>接收告警</th>
                <th>状态</th>
                <th>角色</th>
                <th>注册时间</th>
                <th @click="toggleLastActiveSort" style="cursor: pointer; user-select: none;" title="点击按最后活动时间排序">
                  最后活动时间及IP
                  <span style="font-size: 11px; margin-left: 4px; color: #2563eb; font-weight: bold;">
                    {{ lastActiveSortOrder === 'desc' ? '▼' : '▲' }}
                  </span>
                </th>
                <th>上传数量</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="u in sortedUserList" :key="u.id">
                <td><span class="badge blue" style="font-family:monospace;">ID: {{ u.id }}</span></td>
                <td>{{ u.username }}</td>
                <td class="email-cell">{{ u.email }}</td>
                <td>
                  <input 
                    type="checkbox" 
                    :checked="u.receive_alerts" 
                    @change="toggleAlerts(u)" 
                    :disabled="u.role === 'user'" 
                  />
                </td>
                <td>
                  <span :class="['badge', u.is_active ? 'green' : 'red']">
                    {{ u.is_active ? '正常' : '已禁用' }}
                  </span>
                </td>
                <td>
                  <span v-if="u.role === 'admin'" class="badge gold">Admin</span>
                  <span v-else-if="u.role === 'eng'" class="badge blue">ENG</span>
                  <span v-else class="badge gray">User</span>
                </td>
                <td>{{ fmtDate(u.created_at) }}</td>
                <td>
                  <template v-if="u.last_login_at">
                    {{ fmtDate(u.last_login_at) }}
                    <span v-if="u.last_login_ip" class="ip-text">({{ u.last_login_ip }})</span>
                  </template>
                  <template v-else>-</template>
                </td>
                <td>{{ u.lot_count }}</td>
                <td class="action-cell">
                  <button class="btn-sm" @click="toggleActive(u)" :disabled="u.id === authStore.user?.id">
                    {{ u.is_active ? '禁用' : '启用' }}
                  </button>
                  <select v-model="u.role" @change="setRole(u)" class="role-select" :disabled="u.id === authStore.user?.id">
                    <option value="user">User</option>
                    <option value="eng">ENG</option>
                    <option value="admin">Admin</option>
                  </select>
                  <button class="btn-sm btn-warn" @click="openResetPw(u)">重置帐号</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- 用户操作日志 (仅管理员可见)              -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin" class="settings-card">
        <div class="settings-card-header" @click="userLogExpanded = !userLogExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">📋</span>
            <span>用户操作日志</span>
            <span class="badge blue" style="margin-left: 10px; font-weight: 600; font-size: 12px; padding: 3px 10px; border-radius: 12px;">总记录：{{ userLogTotal }}</span>
          </div>
          <span class="collapse-arrow">{{ userLogExpanded ? '▲' : '▼' }}</span>
        </div>
        <div v-if="userLogExpanded" class="settings-card-body">
          <!-- 筛选工具栏 -->
          <div class="user-log-filter-bar">
            <div class="filter-item">
              <label>操作类型</label>
              <select v-model="userLogFilter.action" @change="loadUserLogs(1)">
                <option value="">全部类型</option>
                <option value="UPLOAD">⬆️ 手动上传</option>
                <option value="DOWNLOAD">⬇️ 手动下载</option>
                <option value="DELETE">🗑️ 手动删除</option>
              </select>
            </div>
            <div class="filter-item">
              <label>对象类型</label>
              <select v-model="userLogFilter.target_type" @change="loadUserLogs(1)">
                <option value="">全部对象</option>
                <option value="LOT_DATA">数据批次</option>
                <option value="PROGRAM_DATA">测试程序</option>
                <option value="REPORT">分析报表</option>
                <option value="DATASHEET">规格书</option>
                <option value="USER">用户管理</option>
              </select>
            </div>
            <div class="filter-item">
              <label>操作人</label>
              <input v-model="userLogFilter.username" @keyup.enter="loadUserLogs(1)" placeholder="按用户名搜索" />
            </div>
            <div class="filter-item">
              <label>关键词</label>
              <input v-model="userLogFilter.keyword" @keyup.enter="loadUserLogs(1)" placeholder="文件名/详情/IP" />
            </div>
            <div class="filter-actions">
              <button type="button" class="btn-primary btn-sm" @click="loadUserLogs(1)" :disabled="userLogLoading">
                {{ userLogLoading ? '查询中...' : '🔍 查询' }}
              </button>
              <button type="button" class="btn-sm" @click="resetUserLogFilter" :disabled="userLogLoading">
                🔄 重置
              </button>
            </div>
          </div>

          <!-- 日志表格 -->
          <div v-if="userLogLoading" class="loading">加载日志中...</div>
          <div v-else-if="userLogList.length === 0" class="empty-tip" style="padding: 24px 0; text-align: center; color: #94a3b8;">
            暂无操作日志记录
          </div>
          <div v-else class="table-responsive" style="margin-top: 14px; overflow-x: auto;">
            <table class="user-table user-log-table">
              <thead>
                <tr>
                  <th style="width: 70px;">ID</th>
                  <th style="width: 160px;">操作时间</th>
                  <th style="width: 120px;">操作人</th>
                  <th style="width: 110px;">操作类型</th>
                  <th style="width: 110px;">对象类型</th>
                  <th>目标名称 / 文件名</th>
                  <th style="width: 140px;">客户端 IP</th>
                  <th>详细说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="log in userLogList" :key="log.id">
                  <td><span class="badge blue" style="font-family:monospace;">#{{ log.id }}</span></td>
                  <td style="white-space: nowrap; font-size: 13px; color: #64748b;">{{ fmtDate(log.created_at) }}</td>
                  <td><strong>{{ log.username || 'System' }}</strong></td>
                  <td>
                    <span v-if="log.action === 'UPLOAD'" class="badge green">⬆️ 上传</span>
                    <span v-else-if="log.action === 'DOWNLOAD'" class="badge blue">⬇️ 下载</span>
                    <span v-else-if="log.action === 'DELETE'" class="badge red">🗑️ 删除</span>
                    <span v-else class="badge gray">{{ log.action }}</span>
                  </td>
                  <td>
                    <span v-if="log.target_type === 'LOT_DATA'" class="badge gray">数据批次</span>
                    <span v-else-if="log.target_type === 'PROGRAM_DATA'" class="badge purple">测试程序</span>
                    <span v-else-if="log.target_type === 'REPORT'" class="badge orange">分析报表</span>
                    <span v-else-if="log.target_type === 'DATASHEET'" class="badge gold">规格书</span>
                    <span v-else-if="log.target_type === 'USER'" class="badge blue">用户管理</span>
                    <span v-else class="badge gray">{{ log.target_type }}</span>
                  </td>
                  <td class="log-target-cell" :title="log.target_name">
                    <span class="target-name-text">{{ log.target_name || '-' }}</span>
                  </td>
                  <td>
                    <span v-if="log.ip_address" style="font-family: monospace; font-size: 12px; color: #475569;">{{ log.ip_address }}</span>
                    <span v-else style="color: #94a3b8;">-</span>
                  </td>
                  <td class="log-detail-cell" :title="log.detail">
                    <span class="detail-text">{{ log.detail || '-' }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- 分页控件 -->
          <div class="user-log-pagination" v-if="userLogTotal > 0">
            <span class="page-info">
              共 <strong>{{ userLogTotal }}</strong> 条记录，第 {{ userLogPage }} / {{ Math.ceil(userLogTotal / userLogPageSize) || 1 }} 页
            </span>
            <div class="page-controls" style="display: flex; align-items: center; gap: 8px;">
              <button class="btn-sm" :disabled="userLogPage <= 1 || userLogLoading" @click="loadUserLogs(userLogPage - 1)">上一页</button>
              <button class="btn-sm" :disabled="userLogPage >= Math.ceil(userLogTotal / userLogPageSize) || userLogLoading" @click="loadUserLogs(userLogPage + 1)">下一页</button>
              <select v-model.number="userLogPageSize" @change="loadUserLogs(1)" class="btn-sm" style="padding: 3px 8px;">
                <option :value="10">10 条/页</option>
                <option :value="20">20 条/页</option>
                <option :value="50">50 条/页</option>
                <option :value="100">100 条/页</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      <!-- ═══════════════════════════════════════ -->
      <!-- Anti + VPN 代理与节点配置 (仅管理员可见) -->
      <!-- ═══════════════════════════════════════ -->
      <div v-if="authStore.isAdmin" class="settings-card">
        <div class="settings-card-header" @click="antiVpnExpanded = !antiVpnExpanded">
          <div class="settings-card-title">
            <span class="settings-icon">🛡️</span>
            <span>Anti + VPN 代理与节点配置</span>
            <span :class="['badge', antiVpnOverview.enabled ? 'green' : 'gray']" style="margin-left:8px">
              {{ antiVpnOverview.enabled ? '已开启' : '已关闭' }}
            </span>
            <span v-if="antiVpnOverview.health.singbox_online" class="badge blue" style="margin-left:6px">
              sing-box {{ antiVpnOverview.health.singbox_version || '在线' }}
            </span>
            <span v-else class="badge red" style="margin-left:6px">sing-box 离线</span>
            <span v-if="antiVpnOverview.health.antigravity_online" class="badge purple" style="margin-left:6px">
              Antigravity 在线
            </span>
            <span v-else class="badge gray" style="margin-left:6px">Antigravity 离线</span>
            <span v-if="activeVpnNode?.last_delay_ms != null" class="badge green" style="margin-left:6px">
              {{ activeVpnNode.last_delay_ms }} ms
            </span>
          </div>
          <span class="collapse-arrow">{{ antiVpnExpanded ? '▲' : '▼' }}</span>
        </div>

        <div v-if="antiVpnExpanded" class="settings-card-body">
          <!-- 总开关与服务状态 -->
          <div class="anti-vpn-top-bar">
            <div class="anti-vpn-switch-box">
              <label class="anti-vpn-switch" :class="{ disabled: antiVpnToggling }">
                <input
                  type="checkbox"
                  :checked="antiVpnOverview.enabled"
                  :disabled="antiVpnToggling"
                  @change="toggleAntiVpn(!antiVpnOverview.enabled)"
                />
                <span class="anti-vpn-slider"></span>
              </label>
              <div>
                <div style="font-weight:600; font-size:14px; color:#1e293b;">
                  Anti + VPN 总开关（仅 Admin 可操作）
                </div>
                <div style="font-size:12px; color:#64748b; margin-top:2px;">
                  开启后 Antigravity-Manager 出站流量经由 sing-box 当前 VPN 节点转发，并同步启用 AI 网关供应商。
                </div>
              </div>
            </div>

            <div class="anti-vpn-meta-actions">
              <a
                :href="antigravityConsoleUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="btn-sm"
                style="text-decoration:none; display:inline-flex; align-items:center; gap:4px;"
              >
                🔗 打开 Antigravity 控制台 ({{ antiVpnOverview.antigravity_public_port }})
              </a>
              <button type="button" class="btn-sm" @click="loadAntiVpnOverview" :disabled="antiVpnLoading">
                {{ antiVpnLoading ? '刷新中...' : '🔄 刷新状态' }}
              </button>
            </div>
          </div>

          <div class="anti-vpn-endpoint-hint">
            <span>内部 AI 网关地址：<code>{{ antiVpnOverview.antigravity_url }}/v1</code></span>
            <span v-if="antiVpnOverview.updated_by" style="margin-left:14px; color:#94a3b8;">
              最近操作：{{ antiVpnOverview.updated_by }}（{{ fmtDate(antiVpnOverview.updated_at || undefined) }}）
            </span>
          </div>

          <div v-if="antiVpnMsg" :class="['msg', antiVpnMsg.ok ? 'success' : 'error']" style="margin-top:10px;">
            {{ antiVpnMsg.text }}
          </div>

          <!-- 节点导入与更换 -->
          <div class="anti-vpn-section">
            <div class="anti-vpn-section-header">
              <div>
                <div class="anti-vpn-section-title">📥 导入 / 更换 VPN 节点（sing-box JSON）</div>
                <div class="anti-vpn-section-sub">支持完整 sing-box 配置文件 JSON、单个 outbound 节点 JSON 或节点数组 JSON</div>
              </div>
              <div class="anti-vpn-import-btns">
                <input
                  ref="antiVpnFileInput"
                  type="file"
                  accept=".json,application/json"
                  style="display:none"
                  @change="handleVpnFileChange"
                />
                <button type="button" class="btn-sm" @click="triggerVpnFileUpload" :disabled="antiVpnImporting">
                  📂 导入 JSON 文件
                </button>
                <button type="button" class="btn-sm" @click="importFromClipboard" :disabled="antiVpnImporting">
                  📋 导入剪贴板内容
                </button>
                <button
                  type="button"
                  class="btn-sm"
                  @click="showAntiVpnPasteBox = !showAntiVpnPasteBox"
                >
                  {{ showAntiVpnPasteBox ? '收起粘贴框' : '✏️ 手动粘贴 JSON' }}
                </button>
              </div>
            </div>

            <div v-if="showAntiVpnPasteBox" class="anti-vpn-paste-box">
              <textarea
                v-model="antiVpnPasteText"
                rows="6"
                placeholder='在此粘贴 sing-box 节点 JSON，例如 {"type":"vless","tag":"JP-Node","server":"...","server_port":443,...} 或完整 sing-box 配置'
              ></textarea>
              <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:8px;">
                <button type="button" class="btn-sm" @click="antiVpnPasteText = ''">清空</button>
                <button
                  type="button"
                  class="btn-primary"
                  style="margin-top:0; padding:6px 16px; font-size:13px;"
                  :disabled="antiVpnImporting || !antiVpnPasteText.trim()"
                  @click="importVpnJsonText(antiVpnPasteText, 'clipboard')"
                >
                  {{ antiVpnImporting ? '导入中...' : '✅ 导入并设为当前节点' }}
                </button>
              </div>
            </div>
          </div>

          <!-- 节点列表 -->
          <div class="anti-vpn-section">
            <div class="anti-vpn-section-header">
              <div class="anti-vpn-section-title">🌐 已导入节点列表 ({{ antiVpnOverview.nodes.length }})</div>
            </div>

            <div v-if="antiVpnOverview.nodes.length === 0" class="empty-tip" style="padding:16px 0;">
              暂未导入任何 sing-box 节点，请点击上方按钮导入 JSON 文件或剪贴板内容。
            </div>
            <div v-else class="table-responsive">
              <table class="user-table">
                <thead>
                  <tr>
                    <th>节点名称</th>
                    <th>协议</th>
                    <th>服务器地址</th>
                    <th>来源</th>
                    <th>最近延迟</th>
                    <th>机房位置</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="node in antiVpnOverview.nodes" :key="node.id" :class="{ 'active-vpn-row': node.is_active }">
                    <td>
                      <strong>{{ node.tag }}</strong>
                      <span v-if="node.is_active" class="badge green" style="margin-left:6px;">当前使用</span>
                    </td>
                    <td><span class="badge purple">{{ node.protocol_type }}</span></td>
                    <td style="font-family:monospace; font-size:12.5px;">
                      {{ node.server || '-' }}<span v-if="node.server_port">:{{ node.server_port }}</span>
                    </td>
                    <td>
                      <span class="badge gray">{{ node.source === 'file' ? 'JSON 文件' : '剪贴板' }}</span>
                    </td>
                    <td>
                      <span v-if="node.last_delay_ms != null" :class="['badge', delayBadgeClass(node.last_delay_ms)]">
                        {{ node.last_delay_ms }} ms
                      </span>
                      <span v-else style="color:#94a3b8;">未测速</span>
                    </td>
                    <td style="font-size:12.5px; color:#334155;">
                      {{ node.last_location || '-' }}
                    </td>
                    <td style="white-space:nowrap;">
                      <button
                        v-if="!node.is_active"
                        type="button"
                        class="btn-sm"
                        style="margin-right:6px;"
                        :disabled="antiVpnSwitchingId === node.id"
                        @click="activateVpnNode(node.id)"
                      >
                        {{ antiVpnSwitchingId === node.id ? '切换中...' : '启用节点' }}
                      </button>
                      <button
                        type="button"
                        class="btn-sm btn-warn"
                        :disabled="antiVpnDeletingId === node.id"
                        @click="deleteVpnNode(node)"
                      >
                        🗑 删除
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- 延迟与机房位置检测 -->
          <div class="anti-vpn-section">
            <div class="anti-vpn-section-header">
              <div>
                <div class="anti-vpn-section-title">📡 当前延迟与 VPN 机房位置检测</div>
                <div class="anti-vpn-section-sub">点击后将通过 sing-box 当前激活节点实时探测代理延迟、出口 IP 与机房归属地</div>
              </div>
              <button
                type="button"
                class="btn-primary"
                style="margin-top:0; padding:8px 18px; font-size:13px;"
                :disabled="antiVpnChecking || !antiVpnOverview.active_node_id"
                @click="checkVpnStatus"
              >
                {{ antiVpnChecking ? '⏳ 正在检测延迟与位置...' : '📡 点击检测延迟与机房位置' }}
              </button>
            </div>

            <div v-if="displayedVpnTelemetry" class="anti-vpn-telemetry-grid">
              <div class="telemetry-item">
                <span class="telemetry-label">当前节点</span>
                <span class="telemetry-value">{{ displayedVpnTelemetry.node_tag || '-' }}</span>
              </div>
              <div class="telemetry-item">
                <span class="telemetry-label">当前延迟</span>
                <span class="telemetry-value">
                  <span
                    v-if="displayedVpnTelemetry.delay_ms != null"
                    :class="['badge', delayBadgeClass(displayedVpnTelemetry.delay_ms)]"
                    style="font-size:13px; padding:3px 10px;"
                  >
                    {{ displayedVpnTelemetry.delay_ms }} ms
                  </span>
                  <span v-else style="color:#dc2626;">不可达 / 未测</span>
                </span>
              </div>
              <div class="telemetry-item">
                <span class="telemetry-label">VPN 机房位置</span>
                <span class="telemetry-value">{{ displayedVpnTelemetry.location || '未知' }}</span>
              </div>
              <div class="telemetry-item">
                <span class="telemetry-label">出口 IP</span>
                <span class="telemetry-value" style="font-family:monospace;">{{ displayedVpnTelemetry.exit_ip || '-' }}</span>
              </div>
              <div class="telemetry-item">
                <span class="telemetry-label">机房运营商 / ASN</span>
                <span class="telemetry-value">{{ displayedVpnTelemetry.isp || '-' }}</span>
              </div>
              <div class="telemetry-item">
                <span class="telemetry-label">检测时间</span>
                <span class="telemetry-value">{{ fmtDate(displayedVpnTelemetry.checked_at || undefined) || '-' }}</span>
              </div>
            </div>

            <div v-if="displayedVpnTelemetry?.error" class="msg error" style="margin-top:10px;">
              ❌ 检测提示：{{ displayedVpnTelemetry.error }}
            </div>
          </div>

          <!-- Antigravity 无头账号与 OAuth 绑定（适配无图形化 Linux） -->
          <div class="anti-vpn-section">
            <div class="anti-vpn-section-header">
              <div>
                <div class="anti-vpn-section-title">🤖 Antigravity 账号与无头 OAuth 配置（适配无浏览器 Linux）</div>
                <div class="anti-vpn-section-sub">
                  服务器无桌面环境时，可在此生成授权链接并在本地浏览器登录，再将跳转后的回调 URL 粘贴回此处完成绑定；或直接导入 Refresh Token。
                </div>
              </div>
              <div class="anti-vpn-import-btns">
                <button type="button" class="btn-sm" @click="loadAgAccounts" :disabled="agAccountsLoading">
                  {{ agAccountsLoading ? '加载中...' : '🔄 同步账号列表' }}
                </button>
                <button type="button" class="btn-sm" @click="refreshAgAccounts" :disabled="agRefreshing">
                  {{ agRefreshing ? '刷新中...' : '⚡ 刷新额度/Token' }}
                </button>
              </div>
            </div>

            <div v-if="agMsg" :class="['msg', agMsg.ok ? 'success' : 'error']" style="margin-bottom:12px;">
              {{ agMsg.text }}
            </div>

            <!-- 1. 无头 OAuth 绑定向导 -->
            <div class="ag-oauth-box">
              <div class="ag-oauth-step-row">
                <span class="ag-step-num">1</span>
                <span style="font-size:13px; color:#334155;">选择授权类型并生成 Google 登录链接：</span>
                <select v-model="agOauthClientKey" class="btn-sm" style="padding:4px 8px;">
                  <option value="antigravity_enterprise">Antigravity (标准版)</option>
                  <option value="antigravity_gcp">Google Cloud / Vertex AI</option>
                </select>
                <button type="button" class="btn-sm" @click="prepareAgOAuthUrl" :disabled="agOauthLoading">
                  {{ agOauthLoading ? '生成中...' : '🔗 生成 OAuth 授权链接' }}
                </button>
              </div>

              <div v-if="agOauthUrl" class="ag-oauth-url-row">
                <input :value="agOauthUrl" readonly class="ag-url-input" />
                <a :href="agOauthUrl" target="_blank" rel="noopener noreferrer" class="btn-sm" style="text-decoration:none;">
                  ↗ 在新标签页打开登录
                </a>
                <button type="button" class="btn-sm" @click="copyAgOAuthUrl">📋 复制链接</button>
              </div>

              <div class="ag-oauth-step-row" style="margin-top:10px;">
                <span class="ag-step-num">2</span>
                <span style="font-size:13px; color:#334155;">
                  完成 Google 授权后，浏览器将跳转到 <code>{{ agOauthRedirectDisplay }}?...</code>（若本机已映射该端口则可能自动绑定，可点击上方“同步账号列表”确认；远程无头部署跳转失败属正常，请复制地址栏完整 URL 粘贴到下方）：
                </span>
              </div>
              <div class="ag-oauth-submit-row">
                <input
                  v-model="agOauthCallbackInput"
                  class="ag-url-input"
                  :placeholder="`粘贴完整回调 URL（如 ${agOauthRedirectDisplay}?state=...&code=...）或授权 code`"
                />
                <button
                  type="button"
                  class="btn-primary"
                  style="margin-top:0; padding:6px 16px; font-size:13px; white-space:nowrap;"
                  :disabled="agOauthSubmitting || !agOauthCallbackInput.trim()"
                  @click="submitAgOAuthCallback"
                >
                  {{ agOauthSubmitting ? '提交中...' : '✅ 提交回调绑定' }}
                </button>
              </div>
            </div>

            <!-- 2. Refresh Token / 账号 JSON 快速导入 -->
            <div class="ag-import-box">
              <div style="font-size:13px; font-weight:600; color:#334155; margin-bottom:6px;">
                📥 通过 Refresh Token 或账号 JSON 导入
              </div>
              <div class="ag-import-grid">
                <input v-model="agImportEmail" class="ag-url-input" placeholder="邮箱（可选，粘贴单条 refresh_token 时填写）" />
                <input v-model="agImportContent" class="ag-url-input" placeholder='粘贴 refresh_token 字符串或导出的 accounts JSON 数组' />
                <button
                  type="button"
                  class="btn-sm"
                  :disabled="agImporting || !agImportContent.trim()"
                  @click="importAgAccounts"
                >
                  {{ agImporting ? '导入中...' : '导入账号' }}
                </button>
              </div>
            </div>

            <!-- 3. 已绑定账号列表 -->
            <div style="margin-top:14px;">
              <div style="font-size:13px; font-weight:600; color:#1e293b; margin-bottom:8px;">
                已绑定 Antigravity 账号 ({{ agAccounts.length }})
              </div>
              <div v-if="agAccounts.length === 0" class="empty-tip" style="padding:12px 0;">
                暂无绑定账号，请通过上方无头 OAuth 向导或 Refresh Token 添加。
              </div>
              <div v-else class="table-responsive">
                <table class="user-table">
                  <thead>
                    <tr>
                      <th>账号邮箱</th>
                      <th>订阅等级 / 状态</th>
                      <th>当前激活</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="acc in agAccounts" :key="acc.id || acc.email" :class="{ 'active-vpn-row': acc.id === agCurrentAccountId }">
                      <td><strong>{{ acc.email || acc.id }}</strong></td>
                      <td>
                        <span v-if="acc.quota?.subscription_tier" class="badge blue" style="margin-right:6px;">
                          {{ acc.quota.subscription_tier }}
                        </span>
                        <span v-if="acc.disabled" class="badge red">已禁用</span>
                        <span v-else-if="acc.quota?.is_forbidden" class="badge orange">受限</span>
                        <span v-else class="badge green">正常</span>
                      </td>
                      <td>
                        <span v-if="acc.id === agCurrentAccountId" class="badge green">★ 当前使用</span>
                        <span v-else style="color:#94a3b8;">备用</span>
                      </td>
                      <td style="white-space:nowrap;">
                        <button
                          v-if="acc.id && acc.id !== agCurrentAccountId"
                          type="button"
                          class="btn-sm"
                          style="margin-right:6px;"
                          @click="switchAgAccount(acc.id)"
                        >
                          设为当前
                        </button>
                        <button
                          v-if="acc.id"
                          type="button"
                          class="btn-sm btn-warn"
                          @click="deleteAgAccount(acc)"
                        >
                          🗑 删除
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 重置帐号弹窗 -->
      <div v-if="resetTarget" class="modal-overlay" @click.self="resetTarget = null">
        <div class="modal">
          <h3>重置帐号</h3>
          <p style="font-size:13px; color:#666; margin-bottom:12px;">
            正在编辑用户（数据库 ID: <strong style="color: #2563eb;">{{ resetTarget.id }}</strong>，原邮箱: <strong style="color: #059669;">{{ resetTarget.email }}</strong>）
          </p>
          <div class="form-field" style="margin-bottom: 12px;">
            <label style="display:block; font-size:13px; margin-bottom:4px; color:#555;">绑定电子邮箱 *</label>
            <input v-model="resetAccountForm.email" type="email" placeholder="user@example.com" class="modal-input" />
          </div>
          <div class="form-field" style="margin-bottom: 12px;">
            <label style="display:block; font-size:13px; margin-bottom:4px; color:#555;">新用户名 *</label>
            <input v-model="resetAccountForm.username" type="text" placeholder="请输入新用户名" class="modal-input" />
          </div>
          <div class="form-field" style="margin-bottom: 12px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
              <label style="font-size:13px; color:#555;">新密码</label>
              <button type="button" class="btn-text-sm" style="background:none; border:none; color:#2563eb; cursor:pointer; font-size:12px;" @click="resetAccountForm.password = generateRandomPw()">🎲 随机生成密码</button>
            </div>
            <input v-model="resetAccountForm.password" type="text" placeholder="留空则不修改密码 (至少8位)" class="modal-input" />
          </div>
          <div v-if="adminPwError" class="msg error" style="margin-bottom:12px; color:#dc2626; font-size:13px;">{{ adminPwError }}</div>
          <div class="modal-actions" style="margin-top: 16px;">
            <button class="btn-primary" @click="doAdminResetAccountPw" :disabled="adminPwLoading">
              {{ adminPwLoading ? '保存中...' : '确认保存' }}
            </button>
            <button class="btn-cancel" @click="resetTarget = null">取消</button>
          </div>
        </div>
      </div>

      <!-- 新增用户弹窗 -->
      <div v-if="showCreateUserModal" class="modal-overlay" @click.self="showCreateUserModal = false">
        <div class="modal">
          <h3>新增用户</h3>
          <div class="form-field" style="margin-bottom: 12px;">
            <label style="display:block; font-size:13px; margin-bottom:4px; color:#555;">用户名 *</label>
            <input v-model="createUserForm.username" type="text" placeholder="请输入用户名" class="modal-input" />
          </div>
          <div class="form-field" style="margin-bottom: 12px;">
            <label style="display:block; font-size:13px; margin-bottom:4px; color:#555;">电子邮箱 *</label>
            <input v-model="createUserForm.email" type="email" placeholder="user@example.com" class="modal-input" />
          </div>
          <div class="form-field" style="margin-bottom: 12px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
              <label style="font-size:13px; color:#555;">密码 *</label>
              <button type="button" class="btn-text-sm" style="background:none; border:none; color:#2563eb; cursor:pointer; font-size:12px;" @click="createUserForm.password = generateRandomPw()">🎲 随机生成密码</button>
            </div>
            <input v-model="createUserForm.password" type="text" placeholder="密码至少8位" class="modal-input" />
          </div>
          <div class="form-field" style="margin-bottom: 12px;">
            <label style="display:block; font-size:13px; margin-bottom:4px; color:#555;">角色权限</label>
            <select v-model="createUserForm.role" class="modal-input" style="background:white;">
              <option value="user">User (普通用户)</option>
              <option value="eng">ENG (工程师)</option>
              <option value="admin">Admin (管理员)</option>
            </select>
          </div>
          <div v-if="createUserError" class="msg error" style="margin-bottom:12px; color:#dc2626; font-size:13px;">{{ createUserError }}</div>
          <div class="modal-actions" style="margin-top: 16px;">
            <button class="btn-primary" @click="doCreateUser" :disabled="createUserLoading">
              {{ createUserLoading ? '创建中...' : '确认创建' }}
            </button>
            <button class="btn-cancel" @click="showCreateUserModal = false">取消</button>
          </div>
        </div>
      </div>

      <!-- 账号凭据信息结果弹窗 -->
      <div v-if="accountResultModal" class="modal-overlay" @click.self="accountResultModal = null">
        <div class="modal">
          <h3 style="color: #16a34a;">✅ {{ accountResultModal.title }}</h3>
          <p style="font-size:13px; color:#666; margin-bottom:12px;">{{ accountResultModal.desc }}</p>
          <div class="result-box" style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px; margin-bottom:16px; font-family:monospace; font-size:14px; line-height:2.0; color:#334155;">
            <div><strong>数据库 ID：</strong> <span style="color:#2563eb; font-weight:bold;">{{ accountResultModal.id }}</span></div>
            <div><strong>电子邮箱：</strong> {{ accountResultModal.email || '-' }}</div>
            <div><strong>用户名：</strong> {{ accountResultModal.username }}</div>
            <div><strong>密码：</strong> {{ accountResultModal.password || '(未变更)' }}</div>
          </div>
          <div class="modal-actions">
            <button class="btn-primary" @click="copyAccountInfo(accountResultModal)">📋 一键复制账号与密码</button>
            <button class="btn-cancel" @click="accountResultModal = null">关闭</button>
          </div>
        </div>
      </div>

      <!-- OSAT 新增/编辑弹窗 -->
      <div v-if="osatModal" class="modal-overlay" @click.self="osatModal = null">
        <div class="modal modal-lg">
          <h3>{{ osatModal.id ? '编辑 OSAT' : '新增 OSAT' }}</h3>
          <div class="form-field quick-ftp-parser">
            <label>自动识别 FTP/SFTP 配置</label>
            <textarea
              v-model="osatQuickInput"
              placeholder="可粘贴带标签配置，或按顺序粘贴：OSAT名称  服务器地址  端口  用户名  密码  Data目录  Summary目录"
            ></textarea>
            <div class="quick-actions">
              <button class="btn-primary small" @click="parseOsatQuickInput">识别填入</button>
              <span class="quick-hint">识别后请确认字段无误，再点击保存。</span>
            </div>
          </div>
          <div class="form-grid">
            <div class="form-field">
              <label>OSAT 名称 *</label>
              <input v-model="osatModal.name" placeholder="如 HTKS_JS, LBS, Chipmore, UCD" />
              <span style="font-size: 11px; color: #64748b; margin-top: 4px; display: block; line-height: 1.4;">
                支持的标准解析格式识别标识: <strong>chipmore, lbs, ksht/htks, ucd</strong> (忽略大小写)
              </span>
            </div>
            <div class="form-field">
              <label>协议 *</label>
              <select v-model="osatModal.protocol" @change="onProtocolChange" style="width:100%;height:38px;border-radius:8px;border:1px solid #e2e8f0;padding:0 12px;box-sizing:border-box;outline:none;">
                <option value="ftp">FTP</option>
                <option value="sftp">SFTP</option>
              </select>
            </div>
            <div class="form-field">
              <label>{{ osatModal.protocol === 'sftp' ? 'SFTP' : 'FTP' }} 服务器地址 *</label>
              <input v-model="osatModal.ftp_host" placeholder="如 192.168.1.100" />
            </div>
            <div class="form-field">
              <label>{{ osatModal.protocol === 'sftp' ? 'SFTP' : 'FTP' }} 端口</label>
              <input v-model.number="osatModal.ftp_port" type="number" :placeholder="osatModal.protocol === 'sftp' ? '22' : '21'" />
            </div>
            <div class="form-field" v-if="osatModal.protocol !== 'sftp'">
              <label>FTP 加密方式</label>
              <select v-model="osatModal.ftp_encryption" style="width:100%;height:38px;border-radius:8px;border:1px solid #e2e8f0;padding:0 12px;box-sizing:border-box;outline:none;">
                <option value="explicit_tls_optional">如果可用，使用显式的 FTP over TLS</option>
                <option value="explicit_tls_required">要求显式的 FTP over TLS</option>
                <option value="implicit_tls_required">要求隐式的 FTP over TLS</option>
                <option value="plain">只使用明文 FTP（不安全）⚠</option>
              </select>
            </div>
            <div class="form-field" v-else>
              <label>SFTP 加密方式</label>
              <input type="text" value="SSH 安全通道（强加密）" disabled style="background-color: #f1f5f9; color: #64748b; width:100%; height:38px; border-radius:8px; border:1px solid #e2e8f0; padding:0 12px; box-sizing:border-box;" />
            </div>
            <div class="form-field">
              <label>{{ osatModal.protocol === 'sftp' ? 'SFTP' : 'FTP' }} 用户名 *</label>
              <input v-model="osatModal.ftp_user" placeholder="登录用户名" />
            </div>
            <div class="form-field">
              <label>{{ osatModal.protocol === 'sftp' ? 'SFTP' : 'FTP' }} 密码 *</label>
              <input v-model="osatModal.ftp_password" type="password" placeholder="登录密码" />
            </div>
            <div class="form-field">
              <label>Data 目录</label>
              <input v-model="osatModal.ftp_remote_dir" placeholder="如 /data 或 /" />
            </div>
            <div class="form-field">
              <label>Summary 目录</label>
              <input v-model="osatModal.ftp_summary_dir" placeholder="如 /Summary 或 /CP Report" />
            </div>
            <div class="form-field">
              <label>抓取开始时间</label>
              <input v-model="osatModal.schedule_start" placeholder="22:00" />
            </div>
            <div class="form-field">
              <label>抓取结束时间</label>
              <input v-model="osatModal.schedule_end" placeholder="08:00" />
            </div>
            <div class="form-field">
              <label>数据类型 (FT/CP)</label>
              <select v-model="osatModal.data_type" style="width:100%;height:38px;border-radius:8px;border:1px solid #e2e8f0;padding:0 12px;box-sizing:border-box;outline:none;">
                <option value="CP">CP (芯片晶圆测试)</option>
                <option value="FT">FT (芯片终测)</option>
              </select>
            </div>
          </div>
          <div class="form-field" style="margin-top:8px">
            <label class="toggle-label" style="font-size:14px">
              <input type="checkbox" v-model="osatModal.enabled" />
              &nbsp;启用定时自动抓取（每5分钟检查一次是否在时间窗口内）
            </label>
          </div>
          <div v-if="osatModalError" class="msg error">{{ osatModalError }}</div>
          <div class="modal-actions" style="margin-top:16px">
            <button class="btn-primary" @click="saveOsatModal" :disabled="osatModalSaving">
              {{ osatModalSaving ? '保存中...' : '保存' }}
            </button>
            <button class="btn-cancel" @click="osatModal = null">取消</button>
          </div>
        </div>
      </div>

    </div>

    <!-- ── OSAT 映射 Tab ── -->
    <div v-if="activeTab === 'osat_mappings'" class="panel">
      <div class="settings-card">
        <div class="settings-card-header">
          <div class="settings-card-title">
            <span class="settings-icon">🔗</span>
            <span>OSAT 映射管理</span>
          </div>
        </div>
        <div class="settings-card-body">
          <div class="action-row" style="display:flex; gap:10px; margin-bottom: 16px;">
            <button class="btn-primary" @click="addMappingRow">➕ 新增映射</button>
            <button class="btn-primary" style="background:#10b981;" @click="triggerMappingUpload">📤 导入 Excel</button>
            <input type="file" ref="mappingUploadInput" style="display:none" accept=".xlsx,.xls" @change="handleMappingUpload" />
            <button class="btn-primary" style="background:#3b82f6;" @click="exportMappingExcel">📥 导出 Excel</button>
            <button class="btn-primary" style="background:#f59e0b;" @click="fetchOsatMappings">🔄 刷新</button>
          </div>
          <table class="log-table">
            <colgroup>
              <col style="width: 60px;" />
              <col style="width: 200px;" />
              <col style="width: 200px;" />
              <col style="width: 120px;" />
            </colgroup>
            <thead>
              <tr>
                <th>ID</th>
                <th>OSAT 产品名 (双击编辑)</th>
                <th>内部产品名 (双击编辑)</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in osatMappings" :key="row.id || row._tempId">
                <td>{{ row.id || '新' }}</td>
                <td @dblclick="editMappingCell(row, 'osat_product_name')">
                  <input v-if="row._editing === 'osat_product_name'" v-model="row.osat_product_name" @blur="saveMappingRow(row)" @keyup.enter="saveMappingRow(row)" class="filter-input-sm" style="width: 100%;" autofocus />
                  <span v-else>{{ row.osat_product_name || '—' }}</span>
                </td>
                <td @dblclick="editMappingCell(row, 'internal_product_name')">
                  <input v-if="row._editing === 'internal_product_name'" v-model="row.internal_product_name" @blur="saveMappingRow(row)" @keyup.enter="saveMappingRow(row)" class="filter-input-sm" style="width: 100%;" autofocus />
                  <span v-else>{{ row.internal_product_name || '—' }}</span>
                </td>
                <td>
                  <button class="btn-sm btn-warn" @click="deleteMappingRow(row)">🗑 删除</button>
                </td>
              </tr>
              <tr v-if="osatMappings.length === 0">
                <td colspan="4" class="empty-tip" style="text-align: center; padding: 20px;">暂无映射记录</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

  </div>
</template>


<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useTimezoneStore, getBrowserTimezone } from '@/stores/timezone'
import { fmtDateTz, COMMON_TIMEZONES } from '@/utils/dateUtils'
import api from '@/api/index'

const authStore = useAuthStore()
const route = useRoute()

// ── Tabs ──
const visibleTabs = computed(() => {
  const list = [
    { key: 'info',   label: '个人信息' },
    { key: 'shares', label: '我的分享' },
  ]
  if (authStore.isAdmin || authStore.isEng) {
    list.push({ key: 'admin',  label: '系统管理' })
    list.push({ key: 'osat_mappings', label: 'OSAT 映射' })
  } else {
    list.push({ key: 'admin',  label: '上传日志' })
  }
  return list
})
const activeTab = ref((route.path === '/settings' && (authStore.isAdmin || authStore.isEng)) ? 'admin' : 'info')

watch(() => route.path, (newPath) => {
  if (newPath === '/settings' && (authStore.isAdmin || authStore.isEng)) {
    activeTab.value = 'admin'
  } else {
    activeTab.value = 'info'
  }
})

// ── 折叠状态 ──
const smtpExpanded    = ref(false)
const osatExpanded    = ref(false)
const ftpLogExpanded  = ref(false)
const userMgmtExpanded = ref(false)
const userLogExpanded  = ref(false)
const tzExpanded      = ref(false)
const antiVpnExpanded = ref(false)

// ── 时区设置 ──
const timezoneStore = useTimezoneStore()
const browserTz     = ref(getBrowserTimezone())
const tzList        = COMMON_TIMEZONES
const tzSelected    = ref(timezoneStore.timezone)
const tzCustom      = ref('')
const tzSaveMsg     = ref<{ok: boolean; text: string} | null>(null)
const tzPreview     = computed(() => {
  const tz = tzCustom.value.trim() || tzSelected.value
  try {
    return new Date().toLocaleString('zh-CN', {
      timeZone: tz, hour12: false,
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit',
    }).replace(/\//g, '-')
  } catch {
    return '无效的时区'
  }
})

function saveTz() {
  const tz = tzCustom.value.trim() || tzSelected.value
  try {
    // 验证时区是否有效
    new Date().toLocaleString('zh-CN', { timeZone: tz })
    timezoneStore.setTimezone(tz)
    tzSaveMsg.value = { ok: true, text: `✅ 时区已设置为 ${tz}，页面所有时间均已更新` }
    setTimeout(() => { tzSaveMsg.value = null }, 4000)
  } catch {
    tzSaveMsg.value = { ok: false, text: `❌ 无效的时区：${tz}，请检查输入` }
  }
}

function resetTzToBrowser() {
  const tz = timezoneStore.resetToBrowser()
  tzSelected.value = tz
  tzCustom.value = ''
  tzSaveMsg.value = { ok: true, text: `✅ 已还原为浏览器时区：${tz}` }
  setTimeout(() => { tzSaveMsg.value = null }, 3000)
}

// ── 个人信息 / 修改密码 ──
const pwForm    = ref({ old: '', new: '', confirm: '' })
const pwLoading = ref(false)
const pwError   = ref('')
const pwSuccess = ref('')

async function handleChangePw() {
  pwError.value = ''
  pwSuccess.value = ''
  if (pwForm.value.new !== pwForm.value.confirm) {
    pwError.value = '两次输入的密码不一致'; return
  }
  if (pwForm.value.new.length < 8) {
    pwError.value = '新密码至少8位'; return
  }
  pwLoading.value = true
  try {
    await api.put('/auth/change-password', {
      old_password: pwForm.value.old,
      new_password: pwForm.value.new,
    })
    pwSuccess.value = '密码已修改，下次登录时请使用新密码'
    pwForm.value = { old: '', new: '', confirm: '' }
  } catch (e: any) {
    pwError.value = e || '修改失败'
  } finally {
    pwLoading.value = false
  }
}

const alertLoading = ref(false)
async function sendTestAlertEmail() {
  alertLoading.value = true
  try {
    const res: any = await api.post('/users/test-ftp-alert')
    alert(res.message || '测试邮件已发送')
  } catch (e: any) {
    alert('发送失败: ' + (e || '未知错误'))
  } finally {
    alertLoading.value = false
  }
}

// ── 分享 ──
interface Share {
  id: number; lot_id: number; lot_filename: string
  shared_by_username: string; shared_to_username: string
  expires_at: string; created_at: string; message?: string
}
const received = ref<Share[]>([])
const sent     = ref<Share[]>([])

async function loadShares() {
  try {
    const [r, s]: any = await Promise.all([
      api.get('/shares/received'),
      api.get('/shares/sent'),
    ])
    received.value = r
    sent.value     = s
  } catch {}
}

async function revokeShare(id: number) {
  try {
    await api.delete(`/shares/${id}`)
    sent.value = sent.value.filter(s => s.id !== id)
  } catch (e: any) {
    alert(e)
  }
}

function daysLeft(expiresAt: string) {
  const ms   = new Date(expiresAt).getTime() - Date.now()
  const days = Math.ceil(ms / 86400000)
  return days > 0 ? `剩余 ${days} 天` : '已过期'
}
function isExpired(expiresAt: string) {
  return new Date(expiresAt).getTime() < Date.now()
}

// ════════════════════════════════════════
// SMTP 邮箱配置
// ════════════════════════════════════════

const emailPresets = [
  { label: 'QQ 邮箱',      host: 'smtp.qq.com',         port: 465, ssl: true  },
  { label: '163 邮箱',     host: 'smtp.163.com',        port: 465, ssl: true  },
  { label: 'Gmail',        host: 'smtp.gmail.com',      port: 465, ssl: true  },
  { label: 'Outlook',      host: 'smtp.office365.com',  port: 587, ssl: false },
]

const smtpForm = ref({
  smtp_host: '',
  smtp_port: 465,
  smtp_user: '',
  smtp_password: '',
  smtp_from: '',
  smtp_ssl: true,
})
const smtpConfigured = ref(false)
const smtpSaving     = ref(false)
const smtpSaveMsg    = ref<{ok: boolean; text: string} | null>(null)
const smtpTestEmail  = ref('')
const smtpTesting    = ref(false)
const smtpTestMsg    = ref<{ok: boolean; text: string} | null>(null)

function applyPreset(preset: typeof emailPresets[0]) {
  smtpForm.value.smtp_host = preset.host
  smtpForm.value.smtp_port = preset.port
  smtpForm.value.smtp_ssl  = preset.ssl
}

async function loadSmtpConfig() {
  try {
    const data: any = await api.get('/settings/smtp')
    smtpConfigured.value = data.is_configured
    if (data.is_configured) {
      smtpForm.value.smtp_host = data.smtp_host || ''
      smtpForm.value.smtp_port = data.smtp_port || 465
      smtpForm.value.smtp_user = data.smtp_user || ''
      smtpForm.value.smtp_from = data.smtp_from || ''
      smtpForm.value.smtp_ssl  = data.smtp_ssl  ?? true
    }
  } catch {}
}

async function saveSmtp() {
  smtpSaveMsg.value = null
  smtpSaving.value = true
  try {
    await api.put('/settings/smtp', smtpForm.value)
    smtpSaveMsg.value = { ok: true, text: '✅ SMTP 配置已保存' }
    smtpConfigured.value = true
  } catch (e: any) {
    smtpSaveMsg.value = { ok: false, text: `❌ 保存失败：${e}` }
  } finally {
    smtpSaving.value = false
  }
}

async function sendTestEmail() {
  smtpTestMsg.value = null
  if (!smtpTestEmail.value) { alert('请输入收件人邮箱'); return }
  smtpTesting.value = true
  try {
    const r: any = await api.post('/settings/smtp/test', { to_email: smtpTestEmail.value })
    smtpTestMsg.value = { ok: true, text: `✅ ${r.message}` }
  } catch (e: any) {
    smtpTestMsg.value = { ok: false, text: `❌ ${e}` }
  } finally {
    smtpTesting.value = false
  }
}

// ── 版本更新信息 ──
const versionExpanded = ref(false)
const versionInfo     = ref({ version: 'V01_20260623', content: '', history: [] as any[] })
const versionSaving   = ref(false)
const versionSaveMsg  = ref<{ok: boolean; text: string} | null>(null)

async function loadVersionInfo() {
  try {
    const data: any = await api.get('/settings/version')
    versionInfo.value = data
  } catch (e) {
    console.error('加载版本信息失败', e)
  }
}

async function saveVersion() {
  versionSaveMsg.value = null
  versionSaving.value = true
  try {
    await api.put('/settings/version', { content: versionInfo.value.content })
    versionSaveMsg.value = { ok: true, text: '✅ 版本更新内容已保存' }
    await loadVersionInfo()
  } catch (e: any) {
    versionSaveMsg.value = { ok: false, text: `❌ 保存失败：${e.message || e}` }
  } finally {
    versionSaving.value = false
  }
}

// ════════════════════════════════════════
// OSAT / FTP 管理
// ════════════════════════════════════════

interface OsatItem {
  id: number; name: string
  protocol?: string
  ftp_host: string; ftp_port: number; ftp_user: string

  ftp_encryption: string; ftp_remote_dir: string; ftp_summary_dir: string
  schedule_start: string; schedule_end: string
  enabled: boolean; data_type: string; created_at?: string; updated_at?: string
  _testing?: boolean; _running?: boolean
  _msg?: { ok: boolean; text: string } | null
}

const osatList = ref<OsatItem[]>([])

function formatFtpEncryption(value: string) {
  const labels: Record<string, string> = {
    explicit_tls_optional: '显式 TLS（可用时）',
    explicit_tls_required: '显式 TLS',
    implicit_tls_required: '隐式 TLS',
    plain: '明文 FTP',
  }
  return labels[value] || '明文 FTP'
}

async function loadOsats() {
  try {
    const data: any = await api.get('/settings/osats')
    osatList.value = data.map((o: any) => ({ ...o, _testing: false, _running: false, _msg: null }))
  } catch {}
}

// OSAT 弹窗
const osatModal      = ref<any>(null)
const osatModalError = ref('')
const osatModalSaving = ref(false)
const osatQuickInput = ref('')

function normalizeFtpHost(raw: string) {
  const value = (raw || '').trim()
  if (!value) return ''
  try {
    const url = value.includes('://') ? new URL(value) : new URL(`ftp://${value}`)
    return url.hostname || value.replace(/^ftp:\/\//i, '').replace(/\/+$/, '')
  } catch {
    return value.replace(/^ftp:\/\//i, '').replace(/\/+$/, '')
  }
}

function inferFtpEncryption(raw: string) {
  const value = (raw || '').toLowerCase()
  if (value.includes('implicit') || value.includes('隐式')) return 'implicit_tls_required'
  if (value.includes('optional') || value.includes('可用')) return 'explicit_tls_optional'
  if (value.includes('tls') || value.includes('加密')) return 'explicit_tls_required'
  if (value.includes('plain') || value.includes('明文') || value.includes('不安全')) return 'plain'
  return osatModal.value?.ftp_encryption || 'plain'
}

function assignOsatField(label: string, value: string) {
  const key = label.toLowerCase().replace(/[：:\s]/g, '')
  const val = value.trim()
  if (!val) return
  if (key.includes('协议') || key.includes('protocol')) {
    const valL = val.toLowerCase()
    if (valL.includes('sftp')) osatModal.value.protocol = 'sftp'
    else if (valL.includes('ftp')) osatModal.value.protocol = 'ftp'
    return true
  }
  if (key.includes('服务器名') || key.includes('osat') || key.includes('名称')) { osatModal.value.name = val; return true }
  if (key.includes('服务器地址') || key.includes('ftp服务器') || key.includes('地址') || key.includes('host')) { osatModal.value.ftp_host = normalizeFtpHost(val); return true }
  if (key.includes('端口')) { osatModal.value.ftp_port = Number(val) || (osatModal.value.protocol === 'sftp' ? 22 : 21); return true }
  if (key.includes('加密')) { osatModal.value.ftp_encryption = inferFtpEncryption(val); return true }
  if (key.includes('用户名') || key.includes('用户')) { osatModal.value.ftp_user = val; return true }
  if (key.includes('密码')) { osatModal.value.ftp_password = val; return true }
  if (key.includes('summary')) { osatModal.value.ftp_summary_dir = val || '/'; return true }
  if (key.includes('data') || key.includes('数据路径') || key.includes('远程根目录')) { osatModal.value.ftp_remote_dir = val || '/'; return true }
  return false
}

function parseSequentialOsatInput(text: string) {
  const tabParts = text.split(/\t+/).map(s => s.trim()).filter(Boolean)
  const parts = tabParts.length >= 4
    ? tabParts
    : text.replace(/\r?\n/g, ' ').split(/\s+/).map(s => s.trim()).filter(Boolean)
  if (parts.length < 5) return false

  const name = parts[0]
  const host = parts[1]
  let cursor = 2
  let port = 21
  if (/^\d+$/.test(parts[cursor] || '')) {
    port = Number(parts[cursor])
    cursor += 1
  }

  const user = parts[cursor]
  const password = parts[cursor + 1]
  const remaining = parts.slice(cursor + 2)
  if (!name || !host || !user || !password || remaining.length < 1) return false

  osatModal.value.name = name
  osatModal.value.ftp_host = normalizeFtpHost(host)
  osatModal.value.ftp_port = port
  osatModal.value.ftp_user = user
  osatModal.value.ftp_password = password
  osatModal.value.ftp_remote_dir = remaining[0] || '/'
  osatModal.value.ftp_summary_dir = remaining.slice(1).join(' ') || '/'
  return true
}

function parseOsatQuickInput() {
  osatModalError.value = ''
  const text = osatQuickInput.value.trim()
  if (!text) {
    osatModalError.value = '请先粘贴 FTP 配置内容'
    return
  }

  if (text.includes('\t') && parseSequentialOsatInput(text)) {
    return
  }

  let matchedLabel = false
  text.split(/\r?\n/).forEach(line => {
    const pairs = [...line.matchAll(/([^：:\s]+(?:\s*[^：:\s]+)*)[：:]\s*([^：:]+?)(?=\s+[^：:\s]+(?:\s*[^：:\s]+)*[：:]|$)/g)]
    if (pairs.length) {
      pairs.forEach(match => {
        const label = match[1]
        const value = match[2]
        if (label && value && assignOsatField(label, value)) matchedLabel = true
      })
    }
  })

  if (!matchedLabel && !parseSequentialOsatInput(text)) {
    osatModalError.value = '未识别成功，请检查是否包含 OSAT名称、服务器地址、用户名、密码、Data目录、Summary目录'
    return
  }

  if (!osatModal.value.schedule_start) osatModal.value.schedule_start = '22:00'
  if (!osatModal.value.schedule_end) osatModal.value.schedule_end = '08:00'
  if (!osatModal.value.data_type) osatModal.value.data_type = 'CP'
  if (!osatModal.value.ftp_encryption) osatModal.value.ftp_encryption = 'plain'
}

function onProtocolChange() {
  if (osatModal.value.protocol === 'sftp') {
    if (osatModal.value.ftp_port === 21) {
      osatModal.value.ftp_port = 22
    }
  } else {
    if (osatModal.value.ftp_port === 22) {
      osatModal.value.ftp_port = 21
    }
  }
}

function openOsatModal(osat: OsatItem | null) {
  osatModalError.value = ''
  osatQuickInput.value = ''
  if (osat) {
    osatModal.value = {
      id: osat.id,
      name: osat.name,
      protocol: osat.protocol || 'ftp',
      ftp_host: osat.ftp_host,
      ftp_port: osat.ftp_port,
      ftp_user: osat.ftp_user,
      ftp_encryption: osat.ftp_encryption || 'plain',
      ftp_password: '',          // 密码不回显，编辑时需重新输入
      ftp_remote_dir: osat.ftp_remote_dir,
      ftp_summary_dir: osat.ftp_summary_dir || '/',
      schedule_start: osat.schedule_start,
      schedule_end: osat.schedule_end,
      enabled: osat.enabled,
      data_type: osat.data_type || 'CP',
    }
  } else {
    osatModal.value = {
      id: null,
      name: '',
      protocol: 'ftp',
      ftp_host: '', ftp_port: 21, ftp_user: '',
      ftp_encryption: 'plain',
      ftp_password: '', ftp_remote_dir: '/', ftp_summary_dir: '/',
      schedule_start: '22:00', schedule_end: '08:00', enabled: false,
      data_type: 'CP',
    }
  }
}

async function saveOsatModal() {
  osatModalError.value = ''
  const label = osatModal.value.protocol === 'sftp' ? 'SFTP' : 'FTP'
  if (!osatModal.value.name) { osatModalError.value = '请填写 OSAT 名称'; return }
  if (!osatModal.value.ftp_host) { osatModalError.value = `请填写 ${label} 地址`; return }
  if (!osatModal.value.ftp_user) { osatModalError.value = `请填写 ${label} 用户名`; return }
  if (!osatModal.value.id && !osatModal.value.ftp_password) { osatModalError.value = `请填写 ${label} 密码`; return }

  osatModalSaving.value = true
  try {
    if (osatModal.value.id) {
      await api.put(`/settings/osats/${osatModal.value.id}`, osatModal.value)
    } else {
      await api.post('/settings/osats', osatModal.value)
    }
    osatModal.value = null
    await loadOsats()
  } catch (e: any) {
    osatModalError.value = `保存失败：${e}`
  } finally {
    osatModalSaving.value = false
  }
}

async function deleteOsat(osat: OsatItem) {
  if (!confirm(`确认删除 OSAT「${osat.name}」？关联的上传日志也将一并删除。`)) return
  try {
    await api.delete(`/settings/osats/${osat.id}`)
    await loadOsats()
  } catch (e: any) {
    alert(`删除失败：${e}`)
  }
}

async function testOsatFtp(osat: OsatItem) {
  osat._testing = true
  osat._msg = null
  try {
    const r: any = await api.post(`/settings/osats/${osat.id}/test`)
    osat._msg = { ok: true, text: `✅ ${r.message}` }
  } catch (e: any) {
    osat._msg = { ok: false, text: `❌ ${e}` }
  } finally {
    osat._testing = false
  }
}

async function toggleOsatStatus(osat: OsatItem) {
  osat._running = true
  osat._msg = null
  const newStatus = !osat.enabled
  try {
    const payload = {
      name: osat.name,
      ftp_host: osat.ftp_host,
      ftp_port: osat.ftp_port,
      ftp_user: osat.ftp_user,
      ftp_encryption: osat.ftp_encryption || 'plain',
      ftp_password: '******',
      ftp_remote_dir: osat.ftp_remote_dir,
      ftp_summary_dir: osat.ftp_summary_dir || '/',
      schedule_start: osat.schedule_start,
      schedule_end: osat.schedule_end,
      enabled: newStatus,
      data_type: osat.data_type,
    }
    await api.put(`/settings/osats/${osat.id}`, payload)
    osat.enabled = newStatus

    if (newStatus) {
      const r: any = await api.post(`/settings/osats/${osat.id}/run-now`)
      osat._msg = { ok: true, text: `✅ 已成功启用定时抓取，并触发了立即执行：${r.message}` }
    } else {
      osat._msg = { ok: true, text: `⏹ 已成功停止定时抓取任务` }
    }
  } catch (e: any) {
    osat._msg = { ok: false, text: `❌ 操作失败：${e}` }
  } finally {
    osat._running = false
  }
}

// ── FTP 上传日志 ──
interface FtpLog {
  id: number; osat_id: number; osat_name?: string
  remote_path: string; filename?: string; status: string
  error_msg?: string; file_size?: number; lot_id_created?: number
  uploaded_at?: string
  _downloading?: boolean
}
const ftpLogs        = ref<FtpLog[]>([])
const logsLoading    = ref(false)
const logFilterOsat  = ref<number | ''>('')
const logFilterStatus = ref('success')
const logPage        = ref(1)


// ── 🔍 全量 FTP 快照检索页面 ──
const snapshotItems        = ref<FtpLog[]>([])
const snapshotLoading      = ref(false)
const snapshotSearchQuery  = ref('')
const snapshotFilterOsat   = ref<number | ''>('')
const snapshotFilterStatus = ref('')
const snapshotPage         = ref(1)
const snapshotPageSize     = ref(20)
const snapshotTotal        = ref(0)

let snapshotSearchTimer: any = null

function onSnapshotSearchInput() {
  snapshotPage.value = 1
  if (snapshotSearchTimer) clearTimeout(snapshotSearchTimer)
  snapshotSearchTimer = setTimeout(() => {
    loadSnapshotSearch()
  }, 250)
}

async function loadSnapshotSearch() {
  if (!snapshotSearchQuery.value.trim() && !snapshotFilterOsat.value && !snapshotFilterStatus.value) {
    snapshotItems.value = []
    snapshotTotal.value = 0
    return
  }
  snapshotLoading.value = true
  try {
    const params: any = {
      page: snapshotPage.value,
      page_size: snapshotPageSize.value,
      include_scanned: true,
    }
    if (snapshotFilterOsat.value) params.osat_id = snapshotFilterOsat.value
    if (snapshotFilterStatus.value) params.status = snapshotFilterStatus.value
    if (snapshotSearchQuery.value.trim()) params.search = snapshotSearchQuery.value.trim()
    const data: any = await api.get('/settings/ftp-logs', { params })
    snapshotItems.value = data.items || []
    snapshotTotal.value = data.total || 0
  } catch (e: any) {
    console.error('Failed to load snapshot search:', e)
  } finally {
    snapshotLoading.value = false
  }
}

const snapshot48hSummary = ref<any>(null)
const snapshot48hLoading = ref(false)

async function loadSnapshot48hSummary() {
  snapshot48hLoading.value = true
  try {
    const data: any = await api.get('/settings/ftp-logs/snapshot-summary-48h')
    snapshot48hSummary.value = data
  } catch (e) {
    console.error('Failed to load 48h snapshot summary:', e)
  } finally {
    snapshot48hLoading.value = false
  }
}


const snapshotScanning = ref(false)
const currentScanProgress = ref(10)
let scanPollTimer: any = null

async function triggerSnapshotScan() {
  if (snapshotScanning.value) return
  snapshotScanning.value = true
  currentScanProgress.value = 10

  try {
    const res: any = await api.post('/settings/ftp-logs/trigger-snapshot-scan')
    await loadSnapshot48hSummary()

    if (scanPollTimer) clearInterval(scanPollTimer)
    scanPollTimer = setInterval(async () => {
      await loadSnapshot48hSummary()
      if (snapshot48hSummary.value) {
        if (snapshot48hSummary.value.status === 'running') {
          currentScanProgress.value = snapshot48hSummary.value.progress_pct || 10
        } else {
          clearInterval(scanPollTimer)
          scanPollTimer = null
          snapshotScanning.value = false
          currentScanProgress.value = 100
        }
      }
    }, 10000)
  } catch (e: any) {
    snapshotScanning.value = false
    if (scanPollTimer) clearInterval(scanPollTimer)
    alert('❌ 触发快照扫描失败: ' + (e.response?.data?.detail || e.message || e))
  }
}

function resetSnapshotSearch() {
  snapshotSearchQuery.value = ''
  snapshotFilterOsat.value = ''
  snapshotFilterStatus.value = ''
  snapshotPage.value = 1
  snapshotItems.value = []
  snapshotTotal.value = 0
  loadSnapshot48hSummary()
}
const logPageSize    = ref(20)
const logTotal       = ref(0)



async function loadFtpLogs() {
  logsLoading.value = true
  try {
    const params: any = { page: logPage.value, page_size: logPageSize.value }
    if (logFilterOsat.value) params.osat_id = logFilterOsat.value
    if (logFilterStatus.value) params.status = logFilterStatus.value
    const data: any = await api.get('/settings/ftp-logs', { params })
    ftpLogs.value = data.items || []
    logTotal.value = data.total || 0
  } catch {} finally {
    logsLoading.value = false
  }
}

async function retryFtpLog(logId: number) {
  try {
    const res: any = await api.post(`/settings/ftp-logs/${logId}/retry`)
    alert(res.message || '重试任务已提交')
    await loadFtpLogs()
  } catch (err: any) {
    alert(err.response?.data?.detail || '重试失败')
  }
}

async function skipFtpLog(logId: number) {
  if (!confirm('确认跳过此失效文件？跳过后的记录将更新为 manual skip 且不再显示在失效列表中。')) return
  try {
    const res: any = await api.post(`/settings/ftp-logs/${logId}/skip`)
    alert(res.message || '已成功标记为 manual skip')
    await loadFtpLogs()
  } catch (err: any) {
    alert(err.response?.data?.detail || '跳过操作失败')
  }
}

async function downloadRawFtpLog(log: any) {
  if (!log || !log.id) return
  log._downloading = true
  try {
    const res: any = await api.get(`/settings/ftp-logs/${log.id}/download`, {
      responseType: 'blob',
    })
    const blobData = res.data instanceof Blob ? res.data : new Blob([res.data])
    let filename = log.filename || (log.remote_path ? log.remote_path.split('/').pop() : '') || `ftp_file_${log.id}.dat`

    // Extract filename from Content-Disposition header if available
    const disposition = res.headers?.['content-disposition'] || ''
    if (disposition.includes('filename*=')) {
      const match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
      if (match && match[1]) {
        filename = decodeURIComponent(match[1])
      }
    } else if (disposition.includes('filename=')) {
      const match = disposition.match(/filename="?([^";]+)"?/i)
      if (match && match[1]) {
        filename = decodeURIComponent(match[1])
      }
    }

    const url = window.URL.createObjectURL(blobData)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  } catch (err: any) {
    alert(err.response?.data?.detail || '下载原文件失败，请检查网络或远端 FTP 是否可达')
  } finally {
    log._downloading = false
  }
}

// ── Manual Upload Logs ──
interface ManualLog {
  upload_type: string
  id: number
  filename: string
  upload_date: string
  status: string
  error_msg?: string
  file_size?: number
  uploader_name?: string
  uploader_id?: number
  _retrying?: boolean
  _downloading?: boolean
}
const manualLogs        = ref<ManualLog[]>([])
const manualLogsLoading = ref(false)
const manualLogPage     = ref(1)
const manualLogPageSize = ref(20)
const manualLogTotal    = ref(0)
const activeLogSubTab   = ref('manual')

watch(activeLogSubTab, (newSubTab) => {
  if (newSubTab === 'search') {
    loadSnapshot48hSummary()
  }
}, { immediate: true })


const manualLogFilterType = ref('')
const manualLogFilterStatus = ref('')
const manualLogFilterOperator = ref('')
const manualOperators = ref<string[]>([])

async function loadManualOperators() {
  try {
    const data: any = await api.get('/settings/manual-operators')
    manualOperators.value = data || []
  } catch {}
}

async function loadManualLogs() {
  manualLogsLoading.value = true
  try {
    const params: any = { page: manualLogPage.value, page_size: manualLogPageSize.value }
    if (manualLogFilterType.value) params.upload_type = manualLogFilterType.value
    if (manualLogFilterStatus.value) params.status = manualLogFilterStatus.value
    if (manualLogFilterOperator.value) params.operator = manualLogFilterOperator.value

    const data: any = await api.get('/settings/manual-logs', { params })
    manualLogs.value = (data.items || []).map((item: any) => ({
      ...item,
      _retrying: false,
      _downloading: false,
    }))
    manualLogTotal.value = data.total || 0
  } catch {} finally {
    manualLogsLoading.value = false
  }
}

async function retryManualLog(log: any) {
  if (!log || !log.id) return
  log._retrying = true
  try {
    const res: any = await api.post(`/settings/manual-logs/${log.upload_type}/${log.id}/retry`)
    alert(res.message || '重试任务已提交')
    await loadManualLogs()
  } catch (err: any) {
    alert(err.response?.data?.detail || '重试失败')
  } finally {
    log._retrying = false
  }
}

async function downloadManualLog(log: any) {
  if (!log || !log.id) return
  log._downloading = true
  try {
    const res: any = await api.get(`/settings/manual-logs/${log.upload_type}/${log.id}/download`, {
      responseType: 'blob',
    })
    const blobData = res.data instanceof Blob ? res.data : new Blob([res.data])
    let filename = log.filename || `manual_${log.upload_type}_${log.id}.dat`

    // Extract filename from Content-Disposition header if available
    const disposition = res.headers?.['content-disposition'] || ''
    if (disposition.includes('filename*=')) {
      const match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
      if (match && match[1]) {
        filename = decodeURIComponent(match[1])
      }
    } else if (disposition.includes('filename=')) {
      const match = disposition.match(/filename="?([^";]+)"?/i)
      if (match && match[1]) {
        filename = decodeURIComponent(match[1])
      }
    }

    const url = window.URL.createObjectURL(blobData)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  } catch (err: any) {
    alert(err.response?.data?.detail || '下载原文件失败')
  } finally {
    log._downloading = false
  }
}

watch(activeTab, (newTab) => {
  if (newTab === 'admin') {
    loadManualLogs()
    if (authStore.isAdmin || authStore.isEng) {
      loadManualOperators()
    }
  }
})

// ── 卡住文件（失败超过上限且从未成功）──
interface StuckFile {
  osat_id: number; osat_name?: string
  remote_path: string; filename: string
  fail_count: number; last_attempt?: string; last_error?: string
  _retrying?: boolean
}
const stuckFiles       = ref<StuckFile[]>([])
const stuckPanelVisible = ref(false)
const stuckMaxRetries  = ref(3)
const stuckRetrying    = ref(false)
const stuckMsg         = ref<{ok: boolean; text: string} | null>(null)

async function loadStuckFiles() {
  stuckMsg.value = null
  try {
    const params: any = {}
    if (logFilterOsat.value) params.osat_id = logFilterOsat.value
    const data: any = await api.get('/settings/ftp-logs/failed-summary', { params })
    stuckFiles.value = (data.items || []).map((f: any) => ({ ...f, _retrying: false }))
    stuckMaxRetries.value = data.max_retries || 3
    stuckPanelVisible.value = true
  } catch (e: any) {
    alert(`加载失败：${e}`)
  }
}

async function retryOneStuck(f: StuckFile) {
  f._retrying = true
  stuckMsg.value = null
  try {
    const r: any = await api.delete('/settings/ftp-logs/failed', {
      params: { remote_path: f.remote_path }
    })
    stuckMsg.value = { ok: true, text: `✅ 已重置「${f.filename}」，下次扫描将重新尝试` }
    // 从列表移除
    stuckFiles.value = stuckFiles.value.filter(x => x.remote_path !== f.remote_path)
    await loadFtpLogs()
  } catch (e: any) {
    stuckMsg.value = { ok: false, text: `❌ 重置失败：${e}` }
  } finally {
    f._retrying = false
  }
}

async function retryAllStuck() {
  if (!confirm(`确认重试所有 ${stuckFiles.value.length} 个卡住文件？它们将在下次 FTP 扫描时被重新处理。`)) return
  stuckRetrying.value = true
  stuckMsg.value = null
  try {
    const params: any = {}
    if (logFilterOsat.value) params.osat_id = logFilterOsat.value
    const r: any = await api.delete('/settings/ftp-logs/failed', { params })
    stuckMsg.value = { ok: true, text: `✅ ${r.message}` }
    stuckFiles.value = []
    await loadFtpLogs()
  } catch (e: any) {
    stuckMsg.value = { ok: false, text: `❌ 重置失败：${e}` }
  } finally {
    stuckRetrying.value = false
  }
}

// ── Admin：用户管理 ──
interface UserItem {
  id: number; username: string; email: string
  role: string; is_active: boolean; receive_alerts?: boolean
  email_verified: boolean; created_at: string
  last_login_at?: string; last_login_ip?: string; storage_used_bytes?: number; lot_count: number
}
const userList      = ref<UserItem[]>([])
const dailyActiveCount = ref(0)
const lastActiveSortOrder = ref<'desc' | 'asc'>('desc')
const adminLoading  = ref(false)
const resetTarget   = ref<UserItem | null>(null)
const newPwForUser  = ref('')
const adminPwError  = ref('')
const adminPwLoading = ref(false)

const sortedUserList = computed(() => {
  const list = [...userList.value]
  return list.sort((a, b) => {
    const tA = a.last_login_at ? new Date(a.last_login_at).getTime() : 0
    const tB = b.last_login_at ? new Date(b.last_login_at).getTime() : 0
    if (tA === tB) {
      const cA = a.created_at ? new Date(a.created_at).getTime() : 0
      const cB = b.created_at ? new Date(b.created_at).getTime() : 0
      return lastActiveSortOrder.value === 'desc' ? cB - cA : cA - cB
    }
    return lastActiveSortOrder.value === 'desc' ? tB - tA : tA - tB
  })
})

function toggleLastActiveSort() {
  lastActiveSortOrder.value = lastActiveSortOrder.value === 'desc' ? 'asc' : 'desc'
}

const resetAccountForm = ref({ username: '', email: '', password: '' })
const showCreateUserModal = ref(false)
const createUserForm = ref({ username: '', email: '', password: '', role: 'user' })
const createUserLoading = ref(false)
const createUserError = ref('')
const accountResultModal = ref<{ title: string; desc: string; id: number; username: string; email?: string; password?: string } | null>(null)
const importFileInput = ref<HTMLInputElement | null>(null)

function generateRandomPw() {
  const chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*';
  let pw = '';
  for (let i = 0; i < 10; i++) {
    pw += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return pw;
}

function openCreateUserModal() {
  createUserForm.value = { username: '', email: '', password: generateRandomPw(), role: 'user' }
  createUserError.value = ''
  showCreateUserModal.value = true
}

async function doCreateUser() {
  if (!createUserForm.value.username || !createUserForm.value.email || !createUserForm.value.password) {
    createUserError.value = '请填写完整的用户名、邮箱和密码'
    return
  }
  if (createUserForm.value.password.length < 8) {
    createUserError.value = '密码至少8位'
    return
  }
  createUserLoading.value = true
  try {
    const res: any = await api.post('/users/create', createUserForm.value)
    showCreateUserModal.value = false
    accountResultModal.value = {
      title: '成功创建新用户',
      desc: '请保存并交付以下用户凭据信息：',
      id: res.id,
      username: res.username,
      email: res.email,
      password: createUserForm.value.password,
    }
    await loadUsers()
  } catch (e: any) {
    createUserError.value = typeof e === 'string' ? e : (e.message || '创建用户失败')
  } finally {
    createUserLoading.value = false
  }
}

function openResetPw(u: UserItem) {
  resetTarget.value = u
  resetAccountForm.value = { username: u.username, email: u.email, password: '' }
  adminPwError.value = ''
}

async function doAdminResetAccountPw() {
  if (!resetAccountForm.value.username) {
    adminPwError.value = '用户名不能为空'
    return
  }
  if (resetAccountForm.value.password && resetAccountForm.value.password.length < 8) {
    adminPwError.value = '新密码至少8位'
    return
  }
  adminPwLoading.value = true
  try {
    const res: any = await api.put(`/users/${resetTarget.value!.id}/reset-account-password`, {
      username: resetAccountForm.value.username,
      email: resetAccountForm.value.email || undefined,
      new_password: resetAccountForm.value.password || undefined,
    })
    const pw = resetAccountForm.value.password
    resetTarget.value = null
    accountResultModal.value = {
      title: '帐号重置成功',
      desc: '用户的底层数据库 ID 关联未改变，历史关联数据已完整保留：',
      id: res.id,
      username: res.username,
      email: res.email,
      password: pw || '(未修改密码)',
    }
    await loadUsers()
  } catch (e: any) {
    adminPwError.value = typeof e === 'string' ? e : (e.message || '重置失败')
  } finally {
    adminPwLoading.value = false
  }
}

function copyAccountInfo(info: any) {
  const text = `【ATE 用户账号凭据信息】\n数据库 ID: ${info.id}\n电子邮箱: ${info.email || '-'}\n用户名: ${info.username}\n密码: ${info.password || '(未修改)'}`
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => {
      alert('账号凭据信息已成功复制到剪贴板！')
    }).catch(() => {
      alert('复制失败，请手动选择文本复制')
    })
  } else {
    alert(text)
  }
}

async function exportUsers() {
  try {
    const data: any = await api.get('/users/export')
    const jsonStr = JSON.stringify(data, null, 2)
    const blob = new Blob([jsonStr], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `users_backup_${new Date().toISOString().slice(0, 10)}.json`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e: any) {
    alert('导出用户列表失败: ' + e)
  }
}

function triggerImportFile() {
  if (importFileInput.value) {
    importFileInput.value.value = ''
    importFileInput.value.click()
  }
}

async function handleImportFile(e: Event) {
  const target = e.target as HTMLInputElement
  if (!target.files || !target.files[0]) return
  const file = target.files[0]
  const reader = new FileReader()
  reader.onload = async (evt) => {
    try {
      const items = JSON.parse(evt.target?.result as string)
      if (!Array.isArray(items)) {
        alert('导入失败：文件格式不符合要求，必须为 JSON 数组')
        return
      }
      const res: any = await api.post('/users/import', items)
      alert(`导入完成！\n共处理: ${res.imported_count} 条\n成功新增: ${res.created_count} 条\n成功更新: ${res.updated_count} 条` + (res.errors && res.errors.length ? `\n错误失败: ${res.errors.length} 条` : ''))
      await loadUsers()
    } catch (err: any) {
      alert('解析或导入文件过程失败: ' + err)
    }
  }
  reader.readAsText(file)
}

async function loadUsers() {
  adminLoading.value = true
  try {
    const [userData, activeData]: any = await Promise.all([
      api.get('/users'),
      api.get('/users/active/daily').catch(() => ({ count: 0 }))
    ])
    userList.value = userData || []
    if (activeData && activeData.count !== undefined) {
      dailyActiveCount.value = activeData.count
    }
  } catch {} finally {
    adminLoading.value = false
  }
}

async function toggleActive(u: UserItem) {
  try {
    const r: any = await api.put(`/users/${u.id}/toggle-active`)
    u.is_active = r.is_active
  } catch (e: any) { alert(e) }
}

async function toggleAlerts(u: UserItem) {
  try {
    const r: any = await api.put(`/users/${u.id}/toggle-alerts`)
    u.receive_alerts = r.receive_alerts
  } catch (e: any) { alert(e) }
}

async function setRole(u: UserItem) {
  try {
    const r: any = await api.put(`/users/${u.id}/role?role=${u.role}`)
    u.role = r.role
  } catch (e: any) {
    alert(e)
    await loadUsers()
  }
}

// ── Admin：用户操作日志 ──
interface UserLogRecord {
  id: number
  user_id?: number
  username?: string
  action: string
  target_type: string
  target_name?: string
  detail?: string
  ip_address?: string
  created_at?: string
}

const userLogList = ref<UserLogRecord[]>([])
const userLogLoading = ref(false)
const userLogTotal = ref(0)
const userLogPage = ref(1)
const userLogPageSize = ref(20)

const userLogFilter = ref({
  action: '',
  target_type: '',
  username: '',
  keyword: '',
  start_date: '',
  end_date: '',
})

async function loadUserLogs(page = 1) {
  if (!authStore.isAdmin) return
  userLogPage.value = page
  userLogLoading.value = true
  try {
    const params: any = {
      page: userLogPage.value,
      page_size: userLogPageSize.value,
    }
    if (userLogFilter.value.action) params.action = userLogFilter.value.action
    if (userLogFilter.value.target_type) params.target_type = userLogFilter.value.target_type
    if (userLogFilter.value.username.trim()) params.username = userLogFilter.value.username.trim()
    if (userLogFilter.value.keyword.trim()) params.keyword = userLogFilter.value.keyword.trim()
    if (userLogFilter.value.start_date) params.start_date = userLogFilter.value.start_date
    if (userLogFilter.value.end_date) params.end_date = userLogFilter.value.end_date

    const res: any = await api.get('/settings/user-logs', { params })
    userLogList.value = res.items || []
    userLogTotal.value = res.total || 0
  } catch (err: any) {
    console.error('Failed to load user logs:', err)
  } finally {
    userLogLoading.value = false
  }
}

function resetUserLogFilter() {
  userLogFilter.value = {
    action: '',
    target_type: '',
    username: '',
    keyword: '',
    start_date: '',
    end_date: '',
  }
  loadUserLogs(1)
}

watch(userLogExpanded, (expanded) => {
  if (expanded && userLogList.value.length === 0) {
    loadUserLogs(1)
  }
})

const summaryOsats = ref<any[]>([])
const summaryRows = ref<any[]>([])
const summaryLoading = ref(false)
const summaryPage = ref(1)
const summaryPageSize = ref(14)

const totalSummaryRow = computed(() => {
  return summaryRows.value.find((r: any) => r.date === 'total')
})

const dailySummaryRows = computed(() => {
  return summaryRows.value.filter((r: any) => r.date !== 'total')
})

const paginatedDailySummaryRows = computed(() => {
  const start = (summaryPage.value - 1) * summaryPageSize.value
  return dailySummaryRows.value.slice(start, start + summaryPageSize.value)
})

function isManualMode(mode?: string): boolean {
  if (!mode) return false
  const m = String(mode).toLowerCase().trim()
  return m.includes('man')
}

function formatScanMode(mode?: string): string {
  return isManualMode(mode) ? 'Manual' : 'Auto'
}

function parseOsatText(text?: string) {
  if (!text) return []
  return text.split(',').map(item => {
    const parts = item.split(':')
    const name = (parts[0] || '').trim()
    const count = parseInt((parts[1] || '0').trim(), 10) || 0
    return { name, count }
  }).filter(x => x.name)
}

async function loadDailySummary() {
  summaryLoading.value = true
  try {
    const data: any = await api.get('/settings/ftp-logs/daily-summary')
    summaryOsats.value = data.osats || []
    summaryRows.value = data.rows || []
  } catch (e) {
    console.error('Failed to load daily summary:', e)
  } finally {
    summaryLoading.value = false
  }
}

const retryingAllFailed = ref(false)
async function handleRetryAllFailed() {
  if (confirm('确认重试所有失效数据？点击后会将所有失效数据的状态更新为 scanned 并重新下载解析。')) {
    retryingAllFailed.value = true
    try {
      const res: any = await api.post('/settings/ftp-logs/retry-all-failed')
      alert(res.message || '重试所有失效数据请求已提交！')
      await loadFtpLogs()
    } catch (e: any) {
      alert('提交失败：' + (e.response?.data?.detail || e.message || '未知错误'))
    } finally {
      retryingAllFailed.value = false
    }
  }
}

const processingExistingLocal = ref(false)
async function handleProcessExistingLocal() {
  if (confirm("确定要立即扫描并处理目前本地 /download 和 /extracted 目录下的所有文件吗？\n（无论 OSAT 定时配置是否开启，都会立即启动后台解析和自动入库校验）")) {
    processingExistingLocal.value = true
    try {
      const res: any = await api.post('/settings/ftp-logs/process-existing')
      alert(res.message || "后台处理任务已成功提交！")
      await loadFtpLogs()
    } catch (e: any) {
      alert("提交失败：" + (e.response?.data?.detail || e.message || "未知错误"))
    } finally {
      processingExistingLocal.value = false
    }
  }
}

// ── OSAT 映射管理 ──
const osatMappings = ref<any[]>([])
const mappingUploadInput = ref<HTMLInputElement | null>(null)

async function fetchOsatMappings() {
  try {
    const res = await api.get('/osat-mappings')
    osatMappings.value = res.data.map((r: any) => ({ ...r, _editing: null }))
  } catch (e: any) {
    console.warn('加载 OSAT 映射失败：', e)
  }
}

function addMappingRow() {
  osatMappings.value.unshift({
    _tempId: Date.now(),
    id: null,
    osat_product_name: '',
    internal_product_name: '',
    _editing: 'osat_product_name'
  })
}

function editMappingCell(row: any, field: string) {
  row._editing = field
}

async function saveMappingRow(row: any) {
  if (!row._editing) return
  const currentEditing = row._editing
  row._editing = null

  if (!row.id && !row.osat_product_name && !row.internal_product_name) {
    osatMappings.value = osatMappings.value.filter(r => r !== row)
    return
  }
  
  if (!row.osat_product_name || !row.internal_product_name) {
    alert("OSAT 产品名和内部产品名均不能为空")
    row._editing = currentEditing
    return
  }

  try {
    if (row.id) {
      await api.put(`/osat-mappings/${row.id}`, {
        osat_product_name: row.osat_product_name,
        internal_product_name: row.internal_product_name
      })
    } else {
      const res = await api.post('/osat-mappings', {
        osat_product_name: row.osat_product_name,
        internal_product_name: row.internal_product_name
      })
      row.id = res.data.id
    }
    await fetchOsatMappings()
  } catch (e: any) {
    alert("保存映射失败：" + (e.response?.data?.detail || e.message))
    row._editing = currentEditing
  }
}

async function deleteMappingRow(row: any) {
  if (!row.id) {
    osatMappings.value = osatMappings.value.filter(r => r !== row)
    return
  }
  if (!confirm('确定删除此映射?')) return
  try {
    await api.delete(`/osat-mappings/${row.id}`)
    await fetchOsatMappings()
  } catch (e: any) {
    alert("删除映射失败：" + (e.response?.data?.detail || e.message))
  }
}

function triggerMappingUpload() {
  mappingUploadInput.value?.click()
}

async function handleMappingUpload(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  const formData = new FormData()
  formData.append('file', file)
  try {
    await api.post('/osat-mappings/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    alert('上传成功')
    await fetchOsatMappings()
  } catch (err: any) {
    alert("上传失败：" + (err.response?.data?.detail || err.message))
  } finally {
    if (mappingUploadInput.value) {
      mappingUploadInput.value.value = ''
    }
  }
}

async function exportMappingExcel() {
  try {
    const res = await api.get('/osat-mappings/export', { responseType: 'blob' })
    const url = window.URL.createObjectURL(new Blob([res.data]))
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `osat_mappings_${Date.now()}.xlsx`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  } catch (e: any) {
    alert("导出失败：" + (e.response?.data?.detail || e.message))
  }
}

// ── 工具 ──
function fmtDate(d?: string) {
  return fmtDateTz(d)
}
function fmtBytes(b?: number) {
  if (!b) return '0 B'
  if (b < 1024) return b + ' B'
  if (b < 1024 ** 2) return (b / 1024).toFixed(1) + ' KB'
  if (b < 1024 ** 3) return (b / 1024 ** 2).toFixed(1) + ' MB'
  return (b / 1024 ** 3).toFixed(2) + ' GB'
}

onMounted(async () => {
  await authStore.refreshMe()
  await loadShares()
  await loadManualLogs()
  await loadVersionInfo()
  if (authStore.isAdmin || authStore.isEng) {
    await Promise.all([loadOsats(), loadFtpLogs(), loadSmtpConfig(), loadManualOperators(), loadDailySummary(), fetchOsatMappings()])
  }
  if (authStore.isAdmin) {
    await loadUsers()
    await loadUserLogs()
    await loadAntiVpnOverview()
  }
})

// ════════════════════════════════════════
// Anti + VPN 代理与节点配置 (仅 Admin)
// ════════════════════════════════════════

interface VpnNodeItem {
  id: number
  tag: string
  protocol_type: string
  server?: string | null
  server_port?: number | null
  source: string
  is_active: boolean
  last_delay_ms?: number | null
  last_exit_ip?: string | null
  last_location?: string | null
  last_isp?: string | null
  last_check_error?: string | null
  last_checked_at?: string | null
}

interface AntiVpnOverview {
  enabled: boolean
  active_node_id?: number | null
  antigravity_url: string
  antigravity_public_port: number
  nodes: VpnNodeItem[]
  health: {
    singbox_online: boolean
    singbox_version?: string | null
    singbox_error?: string | null
    antigravity_online: boolean
    antigravity_url: string
    antigravity_error?: string | null
  }
  updated_by?: string | null
  updated_at?: string | null
}

interface VpnTelemetryView {
  node_tag?: string | null
  delay_ms?: number | null
  location?: string | null
  exit_ip?: string | null
  isp?: string | null
  checked_at?: string | null
  error?: string | null
}

const antiVpnLoading = ref(false)
const antiVpnToggling = ref(false)
const antiVpnImporting = ref(false)
const antiVpnChecking = ref(false)
const antiVpnSwitchingId = ref<number | null>(null)
const antiVpnDeletingId = ref<number | null>(null)
const showAntiVpnPasteBox = ref(false)
const antiVpnPasteText = ref('')
const antiVpnFileInput = ref<HTMLInputElement | null>(null)
const antiVpnMsg = ref<{ ok: boolean; text: string } | null>(null)
const antiVpnCheckResult = ref<VpnTelemetryView | null>(null)

const antiVpnOverview = ref<AntiVpnOverview>({
  enabled: false,
  active_node_id: null,
  antigravity_url: 'http://antigravity-manager:8045',
  antigravity_public_port: 8046,
  nodes: [],
  health: {
    singbox_online: false,
    antigravity_online: false,
    antigravity_url: 'http://antigravity-manager:8045',
  },
})

const activeVpnNode = computed(() =>
  antiVpnOverview.value.nodes.find((n) => n.is_active || n.id === antiVpnOverview.value.active_node_id) || null
)

const antigravityConsoleUrl = computed(() => {
  const port = antiVpnOverview.value.antigravity_public_port || 8045
  if (typeof window !== 'undefined' && window.location?.hostname) {
    return `${window.location.protocol}//${window.location.hostname}:${port}`
  }
  return `http://localhost:${port}`
})

const displayedVpnTelemetry = computed<VpnTelemetryView | null>(() => {
  if (antiVpnCheckResult.value) return antiVpnCheckResult.value
  const node = activeVpnNode.value
  if (!node) return null
  if (
    node.last_delay_ms == null &&
    !node.last_location &&
    !node.last_exit_ip &&
    !node.last_check_error
  ) {
    return null
  }
  return {
    node_tag: node.tag,
    delay_ms: node.last_delay_ms,
    location: node.last_location,
    exit_ip: node.last_exit_ip,
    isp: node.last_isp,
    checked_at: node.last_checked_at,
    error: node.last_check_error,
  }
})

function delayBadgeClass(ms: number) {
  if (ms <= 150) return 'green'
  if (ms <= 350) return 'orange'
  return 'red'
}

async function loadAntiVpnOverview() {
  if (!authStore.isAdmin) return
  antiVpnLoading.value = true
  try {
    const res: any = await api.get('/settings/anti-vpn')
    antiVpnOverview.value = res
    if (res?.health?.antigravity_online) {
      await loadAgAccounts()
    }
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 加载 Anti + VPN 配置失败：${e}` }
  } finally {
    antiVpnLoading.value = false
  }
}

async function toggleAntiVpn(nextEnabled: boolean) {
  if (!authStore.isAdmin) return
  antiVpnMsg.value = null
  antiVpnToggling.value = true
  try {
    const res: any = await api.put('/settings/anti-vpn/toggle', { enabled: nextEnabled })
    antiVpnOverview.value = res
    antiVpnCheckResult.value = null
    antiVpnMsg.value = {
      ok: true,
      text: nextEnabled ? '✅ Anti + VPN 已开启并同步至 sing-box' : '✅ Anti + VPN 已关闭，代理路由已切换为直连',
    }
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 切换失败：${e}` }
  } finally {
    antiVpnToggling.value = false
  }
}

function triggerVpnFileUpload() {
  antiVpnFileInput.value?.click()
}

async function handleVpnFileChange(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    const content = await file.text()
    await importVpnJsonText(content, 'file')
  } finally {
    input.value = ''
  }
}

async function importFromClipboard() {
  antiVpnMsg.value = null
  if (navigator.clipboard && typeof navigator.clipboard.readText === 'function') {
    try {
      const clipText = await navigator.clipboard.readText()
      if (clipText && clipText.trim()) {
        await importVpnJsonText(clipText, 'clipboard')
        return
      }
      antiVpnMsg.value = { ok: false, text: '⚠️ 剪贴板为空，请复制 sing-box JSON 后重试或使用下方粘贴框' }
      showAntiVpnPasteBox.value = true
      return
    } catch {
      // Fallback for non-HTTPS LAN environments where browser blocks clipboard.readText()
    }
  }
  showAntiVpnPasteBox.value = true
  antiVpnMsg.value = { ok: false, text: 'ℹ️ 当前浏览器禁止直接读取剪贴板，请在下方文本框按 Ctrl+V 粘贴 JSON 后导入' }
}

async function importVpnJsonText(content: string, source: 'file' | 'clipboard') {
  if (!authStore.isAdmin) return
  antiVpnMsg.value = null
  antiVpnImporting.value = true
  try {
    const res: any = await api.post('/settings/anti-vpn/nodes/import', {
      content,
      source,
      activate: true,
    })
    antiVpnOverview.value = res.overview
    antiVpnCheckResult.value = null
    antiVpnPasteText.value = ''
    showAntiVpnPasteBox.value = false
    antiVpnMsg.value = { ok: true, text: `✅ 成功导入 ${res.imported_count || 1} 个 VPN 节点并已切换激活` }
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 导入失败：${e}` }
  } finally {
    antiVpnImporting.value = false
  }
}

async function activateVpnNode(nodeId: number) {
  if (!authStore.isAdmin) return
  antiVpnMsg.value = null
  antiVpnSwitchingId.value = nodeId
  try {
    const res: any = await api.post(`/settings/anti-vpn/nodes/${nodeId}/activate`)
    antiVpnOverview.value = res
    antiVpnCheckResult.value = null
    antiVpnMsg.value = { ok: true, text: '✅ 已切换当前激活 VPN 节点' }
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 切换节点失败：${e}` }
  } finally {
    antiVpnSwitchingId.value = null
  }
}

async function deleteVpnNode(node: VpnNodeItem) {
  if (!authStore.isAdmin) return
  if (!confirm(`确定删除 VPN 节点「${node.tag}」吗？`)) return
  antiVpnMsg.value = null
  antiVpnDeletingId.value = node.id
  try {
    const res: any = await api.delete(`/settings/anti-vpn/nodes/${node.id}`)
    antiVpnOverview.value = res
    if (antiVpnCheckResult.value?.node_tag === node.tag) {
      antiVpnCheckResult.value = null
    }
    antiVpnMsg.value = { ok: true, text: `✅ 已删除节点「${node.tag}」` }
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 删除失败：${e}` }
  } finally {
    antiVpnDeletingId.value = null
  }
}

async function checkVpnStatus() {
  if (!authStore.isAdmin) return
  antiVpnMsg.value = null
  antiVpnChecking.value = true
  try {
    const res: any = await api.post('/settings/anti-vpn/check', {
      node_id: antiVpnOverview.value.active_node_id,
    })
    antiVpnCheckResult.value = {
      node_tag: res.node_tag,
      delay_ms: res.delay_ms,
      location: res.location,
      exit_ip: res.exit_ip,
      isp: res.isp,
      checked_at: res.checked_at,
      error: res.error,
    }
    await loadAntiVpnOverview()
  } catch (e: any) {
    antiVpnMsg.value = { ok: false, text: `❌ 检测失败：${e}` }
  } finally {
    antiVpnChecking.value = false
  }
}

// ── Antigravity 无头账号管理 ──
const agAccounts = ref<any[]>([])
const agCurrentAccountId = ref<string | null>(null)
const agAccountsLoading = ref(false)
const agRefreshing = ref(false)
const agOauthClientKey = ref('antigravity_enterprise')
const agOauthLoading = ref(false)
const agOauthUrl = ref('')
const agOauthState = ref('')
const agOauthRedirectUri = ref('')
const agOauthCallbackInput = ref('')

const agOauthRedirectDisplay = computed(() =>
  agOauthRedirectUri.value || `http://localhost:${antiVpnOverview.value.antigravity_public_port || 8046}/auth/callback`
)
const agOauthSubmitting = ref(false)
const agImportEmail = ref('')
const agImportContent = ref('')
const agImporting = ref(false)
const agMsg = ref<{ ok: boolean; text: string } | null>(null)

async function loadAgAccounts() {
  if (!authStore.isAdmin) return
  agAccountsLoading.value = true
  try {
    const res: any = await api.get('/settings/anti-vpn/antigravity/accounts')
    agAccounts.value = res.accounts || []
    agCurrentAccountId.value = res.current_account_id || null
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 获取账号列表失败：${e}` }
  } finally {
    agAccountsLoading.value = false
  }
}

async function prepareAgOAuthUrl() {
  if (!authStore.isAdmin) return
  agMsg.value = null
  agOauthLoading.value = true
  try {
    const res: any = await api.get('/settings/anti-vpn/antigravity/oauth-url', {
      params: { client_key: agOauthClientKey.value },
    })
    agOauthUrl.value = res.url || ''
    agOauthState.value = res.state || ''
    agOauthRedirectUri.value = res.redirect_uri || ''
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 生成授权链接失败：${e}` }
  } finally {
    agOauthLoading.value = false
  }
}

async function copyAgOAuthUrl() {
  if (!agOauthUrl.value) return
  try {
    await navigator.clipboard.writeText(agOauthUrl.value)
    agMsg.value = { ok: true, text: '✅ 授权链接已复制到剪贴板' }
  } catch {
    agMsg.value = { ok: false, text: 'ℹ️ 请手动选中上方文本框中的链接复制' }
  }
}

async function submitAgOAuthCallback() {
  if (!authStore.isAdmin || !agOauthCallbackInput.value.trim()) return
  agMsg.value = null
  agOauthSubmitting.value = true
  try {
    const res: any = await api.post('/settings/anti-vpn/antigravity/oauth-submit', {
      callback_input: agOauthCallbackInput.value.trim(),
      state: agOauthState.value || undefined,
    })
    agAccounts.value = res.accounts?.accounts || []
    agCurrentAccountId.value = res.accounts?.current_account_id || null
    agOauthCallbackInput.value = ''
    agOauthUrl.value = ''
    agOauthState.value = ''
    agOauthRedirectUri.value = ''
    agMsg.value = { ok: true, text: '✅ Antigravity 账号 OAuth 授权绑定成功' }
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 回调绑定失败：${e}` }
  } finally {
    agOauthSubmitting.value = false
  }
}

async function importAgAccounts() {
  if (!authStore.isAdmin || !agImportContent.value.trim()) return
  agMsg.value = null
  agImporting.value = true
  try {
    const res: any = await api.post('/settings/anti-vpn/antigravity/accounts/import', {
      content: agImportContent.value.trim(),
      email: agImportEmail.value.trim() || undefined,
    })
    agAccounts.value = res.accounts?.accounts || []
    agCurrentAccountId.value = res.accounts?.current_account_id || null
    agImportContent.value = ''
    agImportEmail.value = ''
    agMsg.value = { ok: true, text: '✅ 账号凭据导入成功' }
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 导入失败：${e}` }
  } finally {
    agImporting.value = false
  }
}

async function refreshAgAccounts() {
  if (!authStore.isAdmin) return
  agMsg.value = null
  agRefreshing.value = true
  try {
    const res: any = await api.post('/settings/anti-vpn/antigravity/accounts/refresh')
    agAccounts.value = res.accounts?.accounts || []
    agCurrentAccountId.value = res.accounts?.current_account_id || null
    agMsg.value = { ok: true, text: '✅ 已触发账号额度与 Token 刷新' }
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 刷新失败：${e}` }
  } finally {
    agRefreshing.value = false
  }
}

async function switchAgAccount(accountId: string) {
  if (!authStore.isAdmin) return
  agMsg.value = null
  try {
    const res: any = await api.post('/settings/anti-vpn/antigravity/accounts/switch', { account_id: accountId })
    agAccounts.value = res.accounts?.accounts || []
    agCurrentAccountId.value = res.accounts?.current_account_id || null
    agMsg.value = { ok: true, text: '✅ 已切换当前使用账号' }
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 切换账号失败：${e}` }
  }
}

async function deleteAgAccount(acc: any) {
  if (!authStore.isAdmin || !acc?.id) return
  if (!confirm(`确定删除 Antigravity 账号「${acc.email || acc.id}」吗？`)) return
  agMsg.value = null
  try {
    const res: any = await api.delete(`/settings/anti-vpn/antigravity/accounts/${encodeURIComponent(acc.id)}`)
    agAccounts.value = res.accounts?.accounts || []
    agCurrentAccountId.value = res.accounts?.current_account_id || null
    agMsg.value = { ok: true, text: `✅ 已删除账号「${acc.email || acc.id}」` }
  } catch (e: any) {
    agMsg.value = { ok: false, text: `❌ 删除失败：${e}` }
  }
}
</script>


<style scoped>
.profile-page { width: 100%; max-width: 1600px; margin: 0 auto; padding: 24px; box-sizing: border-box; }

/* 页头 */
.page-header { background: white; border-radius: 12px; padding: 24px 28px; margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }
.avatar-block { display: flex; align-items: center; gap: 18px; }
.avatar { width: 64px; height: 64px; background: linear-gradient(135deg, #3b82f6, #8b5cf6); border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 26px; font-weight: 700; color: white; }
.username { font-size: 20px; font-weight: 600; color: #1a1a2e; }
.badges { display: flex; gap: 6px; margin-top: 6px; flex-wrap: wrap; }
.badge { font-size: 12px; padding: 2px 8px; border-radius: 20px; font-weight: 500; }
.badge.blue  { background: #eff6ff; color: #3b82f6; }
.badge.gold  { background: #fffbeb; color: #d97706; }
.badge.green { background: #f0fdf4; color: #16a34a; }
.badge.red   { background: #fef2f2; color: #dc2626; }
.badge.gray  { background: #f3f4f6; color: #6b7280; }
.badge.purple { background: #f5f3ff; color: #7c3aed; }
.badge.orange { background: #fff7ed; color: #ea580c; }

/* Tabs */
.tabs { display: flex; gap: 4px; margin-bottom: 20px; }
.tab-btn { padding: 8px 20px; border: none; border-radius: 8px; font-size: 14px; cursor: pointer; background: white; color: #666; box-shadow: 0 1px 4px rgba(0,0,0,0.06); transition: all 0.2s; }
.tab-btn.active { background: #3b82f6; color: white; }
.tab-btn:hover:not(.active) { background: #f0f4ff; color: #3b82f6; }

/* Panel */
.panel { background: #f8fafc; border-radius: 12px; padding: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); display: flex; flex-direction: column; gap: 16px; }

/* 个人信息 */
.info-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; margin-bottom: 32px; }
.info-item { background: #f8fafc; border-radius: 8px; padding: 14px 16px; }
.info-label { font-size: 12px; color: #888; display: block; margin-bottom: 4px; }
.info-value { font-size: 14px; font-weight: 500; color: #1a1a2e; word-break: break-all; }
.section-title { font-size: 15px; font-weight: 600; color: #1a1a2e; margin-bottom: 16px; border-left: 3px solid #3b82f6; padding-left: 10px; }

/* 修改密码 */
.field-row { display: flex; gap: 12px; flex-wrap: wrap; }
.field-row .field { flex: 1; min-width: 200px; }
.field label { display: block; font-size: 13px; color: #555; margin-bottom: 5px; }
.field input { width: 100%; padding: 9px 12px; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 14px; box-sizing: border-box; transition: border-color 0.2s; }
.field input:focus { outline: none; border-color: #3b82f6; }

/* 通用按钮 */
.btn-primary { margin-top: 12px; padding: 9px 24px; background: linear-gradient(135deg, #3b82f6, #8b5cf6); color: white; border: none; border-radius: 8px; font-size: 14px; font-weight: 500; cursor: pointer; transition: opacity 0.2s; }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.msg { font-size: 13px; margin: 10px 0; padding: 8px 12px; border-radius: 6px; }
.msg.error   { background: #fef2f2; color: #dc2626; }
.msg.success { background: #f0fdf4; color: #16a34a; }

/* 分享 */
.share-sections { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.count { background: #3b82f6; color: white; font-size: 11px; border-radius: 10px; padding: 1px 7px; margin-left: 6px; }
.empty-tip { color: #aaa; font-size: 14px; padding: 20px 0; }
.share-card { background: #f8fafc; border-radius: 10px; padding: 14px 16px; margin-bottom: 10px; border: 1px solid #e2e8f0; }
.share-file { font-size: 14px; font-weight: 500; color: #1a1a2e; margin-bottom: 6px; }
.share-meta { display: flex; align-items: center; justify-content: space-between; font-size: 13px; color: #666; }
.share-msg { font-size: 12px; color: #888; margin-top: 6px; font-style: italic; }
.tag { font-size: 12px; background: #eff6ff; color: #3b82f6; padding: 2px 8px; border-radius: 10px; }
.tag.expired { background: #fef2f2; color: #dc2626; }
.btn-revoke { margin-top: 8px; padding: 4px 10px; font-size: 12px; background: transparent; border: 1px solid #fca5a5; color: #dc2626; border-radius: 6px; cursor: pointer; transition: all 0.2s; }
.btn-revoke:hover { background: #fef2f2; }

/* ── 设置卡片 ── */
.settings-card {
  background: white; border-radius: 12px;
  border: 1px solid #e2e8f0;
  overflow: hidden;
  box-shadow: 0 1px 4px rgba(0,0,0,0.04);
}
.settings-card-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 16px 20px; cursor: pointer;
  border-bottom: 1px solid transparent;
  transition: background 0.15s;
  user-select: none;
}
.settings-card-header:hover { background: #f8fafc; }
.settings-card-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; color: #1a1a2e; }
.settings-icon { font-size: 18px; }
.collapse-arrow { color: #aaa; font-size: 12px; }
.settings-card-body { padding: 20px; border-top: 1px solid #f1f5f9; }

/* 快速选择行 */
.quick-select-row { display: flex; align-items: center; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
.quick-label { font-size: 13px; color: #666; white-space: nowrap; }
.preset-btn { padding: 5px 14px; border-radius: 20px; border: 1px solid #e2e8f0; background: white; font-size: 13px; cursor: pointer; transition: all 0.2s; color: #555; }
.preset-btn:hover { border-color: #3b82f6; color: #3b82f6; }
.preset-btn.active { background: #3b82f6; color: white; border-color: #3b82f6; }

/* 表单网格 */
.form-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 14px; }
.form-field label { display: block; font-size: 13px; color: #555; margin-bottom: 5px; font-weight: 500; }
.form-field input, .form-field select, .form-field textarea {
  width: 100%; padding: 9px 12px;
  border: 1px solid #e2e8f0; border-radius: 8px;
  font-size: 14px; box-sizing: border-box;
  transition: border-color 0.2s; background: white; color: #1a1a2e;
}
.form-field textarea { min-height: 86px; resize: vertical; line-height: 1.5; }
.form-field input:focus, .form-field select:focus, .form-field textarea:focus { outline: none; border-color: #3b82f6; box-shadow: 0 0 0 3px rgba(59,130,246,0.1); }
.quick-ftp-parser { margin-bottom: 14px; }
.quick-actions { display: flex; align-items: center; gap: 10px; margin-top: 8px; }
.btn-primary.small { margin-top: 0; padding: 6px 14px; font-size: 12px; border-radius: 6px; }
.quick-hint { font-size: 12px; color: #64748b; }
.toggle-row { display: flex; gap: 16px; align-items: center; margin-top: 4px; }
.toggle-label { display: flex; align-items: center; gap: 6px; font-size: 13px; color: #555; cursor: pointer; }

/* 操作行 */
.action-row { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.test-row { display: flex; align-items: center; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
.test-label { font-size: 13px; color: #666; white-space: nowrap; }
.test-input { flex: 1; min-width: 200px; padding: 8px 12px; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 14px; }
.test-input:focus { outline: none; border-color: #3b82f6; }
.btn-test { padding: 8px 18px; background: linear-gradient(135deg, #059669, #10b981); color: white; border: none; border-radius: 8px; font-size: 13px; cursor: pointer; white-space: nowrap; transition: opacity 0.2s; }
.btn-test:disabled { opacity: 0.5; cursor: not-allowed; }

/* OSAT 卡片 */
.osat-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 16px; margin-bottom: 8px; transition: box-shadow 0.2s; }
.osat-card:hover { box-shadow: 0 2px 12px rgba(0,0,0,0.08); }
.osat-card-header { margin-bottom: 0; }
.osat-title-line { display: flex; align-items: center; justify-content: flex-start; gap: 12px; margin-bottom: 8px; }
.osat-name-row { display: flex; align-items: center; gap: 8px; min-width: 0; }
.osat-name { font-size: 15px; font-weight: 600; color: #1a1a2e; }
.osat-meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; color: #666; line-height: 1.6; }
.osat-actions { display: flex; gap: 6px; flex-wrap: nowrap; }

/* 按钮变体 */
.btn-sm { padding: 4px 10px; font-size: 12px; border-radius: 6px; border: 1px solid #e2e8f0; background: white; cursor: pointer; color: #555; white-space: nowrap; transition: all 0.2s; }
.btn-sm:hover:not(:disabled) { border-color: #3b82f6; color: #3b82f6; }
.btn-sm:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm.btn-warn  { border-color: #fca5a5; color: #dc2626; }
.btn-sm.btn-warn:hover  { background: #fef2f2; }
.btn-sm.btn-green { border-color: #6ee7b7; color: #059669; }
.btn-sm.btn-green:hover { background: #f0fdf4; }
.btn-sm.btn-purple { border-color: #c4b5fd; color: #7c3aed; }
.btn-sm.btn-purple:hover { background: #f5f3ff; }
.loading { color: #aaa; padding: 20px 0; font-size: 14px; }

/* 日志筛选 */
.log-filter-row { display: flex; gap: 8px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.filter-select-sm { padding: 5px 10px; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 13px; background: white; }
.stuck-badge { display: inline-flex; align-items: center; justify-content: center; background: #dc2626; color: white; border-radius: 10px; font-size: 11px; font-weight: 700; min-width: 18px; height: 18px; padding: 0 5px; margin-left: 4px; }

/* 卡住文件面板 */
.stuck-panel { border: 1.5px solid #fca5a5; border-radius: 10px; background: #fff7f7; padding: 14px 16px; margin-bottom: 16px; }
.stuck-panel-header { display: flex; align-items: center; justify-content: space-between; font-size: 13px; font-weight: 600; color: #b91c1c; margin-bottom: 4px; }
.stuck-panel-actions { display: flex; gap: 8px; }

/* 日志表格 */
.log-table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 4px; table-layout: fixed; }
.log-table th { padding: 9px 12px; background: #f8fafc; color: #555; text-align: left; border-bottom: 2px solid #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.log-table td { padding: 9px 12px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; }
.log-table tr:hover td { background: #fafbff; }
.log-path { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #444; }
.log-error { word-break: break-all; color: #dc2626; font-size: 12px; }
.osat-tag { background: #f5f3ff; color: #7c3aed; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 500; }
.log-pagination { display: flex; align-items: center; gap: 12px; justify-content: center; margin-top: 12px; font-size: 13px; color: #666; }

/* 用户表 */
.user-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.user-table th { padding: 10px 12px; background: #f8fafc; color: #555; text-align: left; border-bottom: 2px solid #e2e8f0; }
.user-table td { padding: 10px 12px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; }
.user-table tr:hover td { background: #f8fafc; }
.email-cell { color: #666; font-size: 12px; }
.action-cell { display: flex; gap: 6px; align-items: center; }
.role-select { padding: 3px 8px; font-size: 12px; border-radius: 6px; border: 1px solid #e2e8f0; background: white; cursor: pointer; color: #555; transition: all 0.2s; }
.role-select:focus { outline: none; border-color: #3b82f6; }
.role-select:disabled { opacity: 0.4; cursor: not-allowed; }

/* 弹窗 */
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.4); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: white; border-radius: 14px; padding: 28px 32px; min-width: 360px; max-width: 90vw; box-shadow: 0 20px 60px rgba(0,0,0,0.2); max-height: 90vh; overflow-y: auto; }
.modal-lg { min-width: 600px; }
.modal h3 { margin: 0 0 16px; font-size: 17px; color: #1a1a2e; }
.modal p  { margin: 0 0 16px; font-size: 14px; color: #666; }
.modal-input { width: 100%; padding: 10px 12px; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 14px; box-sizing: border-box; margin-bottom: 12px; }
.modal-input:focus { outline: none; border-color: #3b82f6; }
.modal-actions { display: flex; gap: 10px; }
.btn-cancel { padding: 9px 20px; border-radius: 8px; border: 1px solid #e2e8f0; background: white; font-size: 14px; cursor: pointer; color: #555; }
.btn-cancel:hover { background: #f8fafc; }

/* 时区设置 */
.tz-info-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  background: #f0f7ff;
  border: 1px solid #bae6fd;
  border-radius: 8px;
}
.tz-info-text { font-size: 13px; color: #444; flex: 1; }
.tz-info-text strong { color: #1d4ed8; }
.tz-select {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 13px;
  background: white;
  color: #333;
  outline: none;
  cursor: pointer;
}
.tz-select:focus { border-color: #3b82f6; }
.tz-custom-input {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 13px;
  box-sizing: border-box;
  outline: none;
}
.tz-custom-input:focus { border-color: #3b82f6; }
.tz-preview {
  margin-top: 10px;
  padding: 8px 14px;
  background: #fafafa;
  border: 1px dashed #d1d5db;
  border-radius: 6px;
  font-size: 13px;
  color: #555;
}
.tz-preview strong { color: #0f766e; font-size: 14px; }
.tz-hint {
  margin-top: 10px;
  font-size: 12px;
  color: #9ca3af;
  line-height: 1.6;
  padding: 6px 0;
  border-top: 1px solid #f3f4f6;
}
.ip-text { font-size: 0.85em; color: #64748b; margin-left: 3px; }

/* 用户管理顶部统一按钮 */
.header-actions { display: flex; align-items: center; gap: 8px; margin-right: 12px; }
.mgmt-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 32px;
  padding: 0 14px;
  font-size: 13px;
  font-weight: 500;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  box-sizing: border-box;
  line-height: 1;
  margin: 0 !important;
  transition: all 0.2s ease;
}
.mgmt-btn-primary { background: #3b82f6; color: white; border: 1px solid #3b82f6; }
.mgmt-btn-primary:hover { background: #2563eb; border-color: #2563eb; }
.mgmt-btn-import { background: #eff6ff; color: #2563eb; border: 1px solid #bfdbfe; }
.mgmt-btn-import:hover { background: #dbeafe; border-color: #93c5fd; }
.mgmt-btn-export { background: #f0fdf4; color: #16a34a; border: 1px solid #bbf7d0; }
.mgmt-btn-export:hover { background: #dcfce7; border-color: #86efac; }


/* 48h 快照扫描记录分栏网格 (无外框 精简紧凑版 + 极简行分隔线) */
.snapshot-session-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  background: transparent;
  border-bottom: 1px solid #f1f5f9;
  font-size: 12.5px;
  line-height: 1.6;
}
.snapshot-session-row:last-child {
  border-bottom: none;
}
.sess-col {
  display: flex;
  align-items: center;
  white-space: nowrap;
}
.sess-col.sess-mode {
  flex-shrink: 0;
  margin-right: 2px;
}
.sess-col.sess-mode .badge {
  font-size: 11.5px;
  padding: 1px 6px;
}
.sess-col.sess-time {
  min-width: 145px;
  flex-shrink: 0;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
  color: #334155;
}
.sess-col.sess-duration {
  min-width: 75px;
  flex-shrink: 0;
  color: #2563eb;
  font-weight: 500;
}
.sess-col.sess-duration b {
  margin: 0 1px;
  font-weight: 700;
}
.sess-col.sess-count {
  min-width: 65px;
  flex-shrink: 0;
  color: #0f172a;
  font-weight: 500;
}
.sess-col.sess-count b {
  margin: 0 1px;
  color: #0284c7;
  font-weight: 700;
}
.sess-col.sess-running {
  color: #dc2626;
  font-weight: 600;
}
.sess-col.sess-osats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.osat-chip {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  color: #94a3b8;
  font-size: 11.5px;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
}
.osat-chip.active {
  color: #1d4ed8;
  font-weight: 600;
}
.osat-chip .chip-count {
  display: inline-block;
  min-width: 20px;
  text-align: right;
}

/* ── 用户操作日志样式 ── */
.user-log-filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  margin-bottom: 16px;
  background: #f8fafc;
  padding: 12px 16px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}
.user-log-filter-bar .filter-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.user-log-filter-bar .filter-item label {
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}
.user-log-filter-bar .filter-item input,
.user-log-filter-bar .filter-item select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 13px;
  background: white;
  color: #1e293b;
  outline: none;
  transition: border-color 0.2s;
}
.user-log-filter-bar .filter-item input:focus,
.user-log-filter-bar .filter-item select:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.1);
}
.user-log-filter-bar .filter-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}
.user-log-filter-bar .filter-actions button {
  margin-top: 0 !important;
  height: 34px;
  padding: 0 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 500;
  border-radius: 6px;
  box-sizing: border-box;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  transition: all 0.2s;
}
.user-log-filter-bar .filter-actions .btn-primary {
  border: none;
  background: linear-gradient(135deg, #3b82f6, #8b5cf6);
  color: white;
}
.user-log-filter-bar .filter-actions .btn-primary:hover:not(:disabled) {
  opacity: 0.9;
}
.user-log-filter-bar .filter-actions .btn-sm {
  border: 1px solid #cbd5e1;
  background: white;
  color: #475569;
}
.user-log-filter-bar .filter-actions .btn-sm:hover:not(:disabled) {
  border-color: #3b82f6;
  color: #3b82f6;
  background: #f8fafc;
}
.user-log-table th,
.user-log-table td {
  padding: 10px 12px;
  font-size: 13px;
  vertical-align: middle;
}
.user-log-table .log-target-cell,
.user-log-table .log-detail-cell {
  max-width: 260px;
}
.user-log-table .target-name-text,
.user-log-table .detail-text {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.user-log-pagination {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #f1f5f9;
  font-size: 13px;
  color: #64748b;
}

/* ── Anti + VPN 管理卡片样式 ── */
.anti-vpn-top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
  padding: 14px 16px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}
.anti-vpn-switch-box {
  display: flex;
  align-items: center;
  gap: 14px;
}
.anti-vpn-switch {
  position: relative;
  display: inline-block;
  width: 48px;
  height: 26px;
  flex-shrink: 0;
  cursor: pointer;
}
.anti-vpn-switch.disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.anti-vpn-switch input {
  opacity: 0;
  width: 0;
  height: 0;
}
.anti-vpn-slider {
  position: absolute;
  inset: 0;
  background-color: #cbd5e1;
  border-radius: 26px;
  transition: 0.25s;
}
.anti-vpn-slider::before {
  content: "";
  position: absolute;
  height: 20px;
  width: 20px;
  left: 3px;
  bottom: 3px;
  background-color: white;
  border-radius: 50%;
  transition: 0.25s;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
}
.anti-vpn-switch input:checked + .anti-vpn-slider {
  background-color: #16a34a;
}
.anti-vpn-switch input:checked + .anti-vpn-slider::before {
  transform: translateX(22px);
}
.anti-vpn-meta-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.anti-vpn-endpoint-hint {
  margin-top: 10px;
  font-size: 12.5px;
  color: #475569;
}
.anti-vpn-endpoint-hint code {
  background: #f1f5f9;
  padding: 2px 6px;
  border-radius: 4px;
  font-family: monospace;
  color: #0f172a;
}
.anti-vpn-section {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px dashed #e2e8f0;
}
.anti-vpn-section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}
.anti-vpn-section-title {
  font-size: 14px;
  font-weight: 600;
  color: #1e293b;
}
.anti-vpn-section-sub {
  font-size: 12px;
  color: #64748b;
  margin-top: 2px;
}
.anti-vpn-import-btns {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.anti-vpn-paste-box {
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 12px;
}
.anti-vpn-paste-box textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 8px 10px;
  font-family: Consolas, Monaco, monospace;
  font-size: 12.5px;
  resize: vertical;
  outline: none;
}
.anti-vpn-paste-box textarea:focus {
  border-color: #3b82f6;
}
.active-vpn-row {
  background: #f0fdf4;
}
.anti-vpn-telemetry-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px 16px;
}
.telemetry-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.telemetry-label {
  font-size: 12px;
  color: #64748b;
}
.telemetry-value {
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
}
.ag-oauth-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px 16px;
}
.ag-oauth-step-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ag-step-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #3b82f6;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  flex-shrink: 0;
}
.ag-oauth-url-row,
.ag-oauth-submit-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  flex-wrap: wrap;
}
.ag-url-input {
  flex: 1;
  min-width: 220px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12.5px;
  font-family: Consolas, Monaco, monospace;
  background: #fff;
}
.ag-import-box {
  margin-top: 12px;
  padding: 12px 16px;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
}
.ag-import-grid {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
</style>
