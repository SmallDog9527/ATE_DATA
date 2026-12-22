<template>
  <div class="bin-view">
    <!-- 顶部固定栏 -->
    <div class="sticky-header">
      <!-- LOT基本信息栏 -->
      <div class="lot-info-bar" v-if="lotInfo">
        <div class="info-grid">
          <div class="info-item"><span class="label">名称</span><span class="value">{{ lotInfo.filename }}</span></div>
          <div class="info-item"><span class="label">程序</span><span class="value">{{ lotInfo.program }}</span></div>
          <div class="info-item"><span class="label">测试机</span><span class="value">{{ lotInfo.test_machine }}</span></div>
          <div class="info-item"><span class="label">工位数</span><span class="value">{{ lotInfo.station_count }}</span></div>
          <div class="info-item"><span class="label">测试数量</span><span class="value">{{ lotInfo.die_count }}</span></div>
          <div class="info-item">
            <span class="label">良率</span>
            <span class="value" :style="yieldColor(lotInfo.yield_rate)">
              {{ lotInfo.yield_rate ? (lotInfo.yield_rate * 100).toFixed(2) + '%' : '-' }}
            </span>
          </div>
          <div class="info-item"><span class="label">测试阶段</span><span class="value">{{ lotInfo.data_type }}</span></div>
          <div class="info-item"><span class="label">测试日期</span><span class="value">{{ formatDate(lotInfo.test_date) }}</span></div>
        </div>
      </div>

      <!-- Options栏 -->
      <div class="options-bar">
        <div class="opt-group">
          <span class="opt-label">DataRange</span>
          <label><input type="radio" v-model="options.data_range" value="final" @change="onDataRangeChange" /> Final</label>
          <label><input type="radio" v-model="options.data_range" value="original" @change="onDataRangeChange" /> Original</label>
        </div>

        <div class="opt-group">
          <span class="opt-label">Map角度</span>
          <select v-model="options.rotate" @change="onMapRotateChange" style="font-size:12px;padding:2px 6px;border:1px solid #d9d9d9;border-radius:4px">
            <option value="0">0°</option>
            <option value="90">90°</option>
            <option value="180">180°</option>
            <option value="270">270°</option>
          </select>
        </div>

        <div class="opt-group">
          <span class="opt-label">Site</span>
          <label style="cursor: pointer;" @click.prevent="toggleAllSite">
            <input type="checkbox" :checked="isAllSiteChecked" style="pointer-events: none;" /> All
          </label>
          <label v-for="s in allSites" :key="s" style="cursor: pointer;" @click.prevent="toggleSite(s)">
            <input type="checkbox" :checked="isSiteChecked(s)" style="pointer-events: none;" />
            Site{{ s }}
          </label>
        </div>

        <div class="opt-group">
          <label><input type="checkbox" v-model="options.show_yield_plot" @change="renderYieldPlot" /> Yield Plot</label>
          <label><input type="checkbox" v-model="options.show_fail_bin" @change="renderFailBinChart" /> Fail Bin Analysis</label>
        </div>

        <div class="opt-group ink-control-group" v-if="hasCoords">
          <span class="opt-label">Ink规则</span>
          <select
            v-model="selectedInkRuleId"
            @change="onInkRuleSelectionChange"
            class="ink-rule-select"
            :disabled="inkLoading || availableInkRules.length === 0"
          >
            <option v-for="r in availableInkRules" :key="r.rule_id" :value="r.rule_id">
              {{ r.name }}
            </option>
          </select>
          <button
            class="ink-toggle-btn"
            :class="{ active: inkRuleActive }"
            :disabled="inkLoading || !selectedInkRuleId"
            @click="toggleInkRule"
            :title="inkRuleActive ? '点击关闭 Ink 规则，切回原始统计与不含 Ink 的 Map 图' : '点击启用所选 Ink 规则，展示 ink_fail 并切换含 Ink 的 Map 图'"
          >
            <span v-if="inkLoading">⏳ 计算中...</span>
            <span v-else-if="inkRuleActive">🎯 Ink规则: {{ activeInkRuleLabel }} ({{ inkFailCount }})</span>
            <span v-else>🎯 Ink规则</span>
          </button>
        </div>

        <button v-if="showUploadBinNameBtn" class="export-btn" @click="uploadModalVisible = true" style="background: #1890ff; margin-right: 8px;">📝 上传 Bin Name</button>
        <button class="export-btn" @click="openParamAnalysis">📈 参数分析</button>
        <button class="export-btn" @click="handleExport">📁 导出 Excel</button>
      </div>
    </div>

    <!-- Bin汇总表格 -->
    <div class="bin-table-area">
      <table class="bin-table">
        <thead>
          <tr>
            <th>Bin</th>
            <th>Name</th>
            <th v-for="s in displayedSites" :key="s">Site{{ s }}</th>
            <template v-if="showAllSiteColumn">
              <th class="sortable" @click="toggleBinSort">
                All Site
                <span v-if="binSortOrder === 'asc'">↑</span>
                <span v-else-if="binSortOrder === 'desc'">↓</span>
                <span v-else>⇅</span>
              </th>
              <th>% of total</th>
            </template>
            <th>Comment</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="displayedSites.length === 0 && !showAllSiteColumn">
            <td :colspan="3" style="text-align:center;color:#999;padding:20px">No sites selected</td>
          </tr>
          <tr v-else v-for="b in sortedBins" :key="b.bin_number" :class="{ 'pass-row': isPassBin(b.bin_number) }">
            <td>
              <span class="bin-link" @click="openBinDetail(b.bin_number, b.bin_name)">{{ b.bin_number }}</span>
            </td>
            <td>{{ b.bin_name }}</td>
            <td v-for="s in displayedSites" :key="s">
              {{ b.sites[`site${s}`]?.count ?? 0 }}
            </td>
            <template v-if="showAllSiteColumn">
              <td>{{ b.all_site_count }}</td>
              <td>{{ b.all_site_pct?.toFixed(2) }}%</td>
            </template>
            <td>
              <input type="text" v-model="b.comment" @blur="saveComment(b)" placeholder="" 
              style="width: 400px; padding: 2px 4px; border: none; outline: none; background: transparent; font-size: 12px;"/>
            </td>
          </tr>
        </tbody>
        <tfoot>
          <tr class="summary-row">
            <td colspan="2">Passes</td>
            <td v-for="s in displayedSites" :key="s">
              {{ getSitePass(s) }} ({{ getSiteTotal(s) > 0 ? (getSitePass(s) / getSiteTotal(s) * 100).toFixed(2) + '%' : '-' }})
            </td>
            <template v-if="showAllSiteColumn">
              <td>{{ getEffectiveTotalPass() }}</td>
              <td>{{ getTotalAll() > 0 ? (getEffectiveTotalPass() / getTotalAll() * 100).toFixed(2) + '%' : '-' }}</td>
            </template>
            <td></td>
          </tr>
          <tr class="summary-row">
            <td colspan="2">Fails</td>
            <td v-for="s in displayedSites" :key="s">{{ getSiteFail(s) }}</td>
            <template v-if="showAllSiteColumn">
              <td>{{ getTotalFail() }}</td>
              <td>{{ getTotalAll() > 0 ? (getTotalFail() / getTotalAll() * 100).toFixed(2) + '%' : '-' }}</td>
            </template>
            <td></td>
          </tr>
          <tr v-if="inkRuleActive" class="summary-row ink-fail-row">
            <td colspan="2">ink_fail <span class="ink-bin-tag">Bin60</span></td>
            <td v-for="s in displayedSites" :key="s" class="ink-site-empty">-</td>
            <template v-if="showAllSiteColumn">
              <td class="ink-fail-value">{{ inkFailCount }}</td>
              <td class="ink-fail-value">{{ getTotalAll() > 0 ? (inkFailCount / getTotalAll() * 100).toFixed(2) + '%' : '-' }}</td>
            </template>
            <td class="ink-fail-comment">{{ inkBreakdownText }}</td>
          </tr>
          <tr class="summary-row">
            <td colspan="2">Sum</td>
            <td v-for="s in displayedSites" :key="s">{{ getSiteTotal(s) }}</td>
            <template v-if="showAllSiteColumn">
              <td>{{ getTotalAll() }}</td>
              <td>100.00%</td>
            </template>
            <td></td>
          </tr>
        </tfoot>
      </table>
    </div>

    <!-- 底部三栏 -->
    <div class="bottom-area">
      <!-- 左：Bin Map -->
      <div class="map-section" v-show="hasCoords">
        <div class="section-title map-section-header">
          <span>Bin Map</span>
          <span v-if="inkRuleActive" class="map-ink-badge active">
            含 Ink Map · {{ activeInkRuleLabel }} · Bin60_inkfail ({{ inkFailCount }})
          </span>
          <span v-else class="map-ink-badge">原始 Map（不含 Ink）</span>
        </div>
        <div v-if="isTransferFilterActive" class="transfer-map-banner">
          <div class="transfer-map-info">
            <span class="transfer-badge">转移高亮</span>
            <span>
              <template v-if="detailFilterFirst !== null && detailFilterFirst !== ''">首次 <b>Bin{{ detailFilterFirst }}</b></template>
              <template v-if="(detailFilterFirst !== null && detailFilterFirst !== '') && (detailFilterLast !== null && detailFilterLast !== '')"> → </template>
              <template v-if="detailFilterLast !== null && detailFilterLast !== ''">末次 <b>Bin{{ detailFilterLast }}</b></template>
              <template v-if="detailCoordFilter">坐标联动 <b>({{ detailCoordFilter.x }}, {{ detailCoordFilter.y }})</b></template>
              <span class="transfer-count">（共 {{ filteredRetestDetails.length }} 颗，颜色按末次Bin显示）</span>
            </span>
          </div>
          <button class="clear-transfer-btn" @click="clearDetailFilter" title="退出转移高亮，返回全图">✕ 退出转移视图</button>
        </div>
        <div class="map-with-legend" style="position:relative">
          <div class="wafer-coord-panel" @click.stop>
            <div class="wafer-coord-box">
              <label>X=</label>
              <input v-model="mapCoordX" type="number" step="1" class="wafer-coord-input" @keyup.enter="locateBinDie" />
              <label>Y=</label>
              <input v-model="mapCoordY" type="number" step="1" class="wafer-coord-input" @keyup.enter="locateBinDie" />
              <button type="button" class="wafer-coord-btn" @click="locateBinDie">确认</button>
            </div>
            <div v-if="mapCoordError" class="wafer-coord-error">{{ mapCoordError }}</div>
          </div>
          <canvas ref="binMapCanvas" width="800" height="800"
            style="width:800px;height:800px;border:1px solid #eee;flex-shrink:0"></canvas>
          <div ref="binMapTooltipEl" class="bin-tooltip" style="display:none"></div>
          <div ref="binCoordTooltipEl" class="bin-tooltip" style="display:none"></div>
          <div class="bin-legend">
            <div :class="['bin-icon', { selected: selectedBin === null && !isTransferFilterActive }]"
              @click="clearLocatedCoord(false); clearDetailFilter(); selectedBin = null; renderBinMap()">
              <span class="bin-dot" style="background:#aaa"></span>
              <span>ALL</span>
            </div>
            <div v-if="inkRuleActive"
              :class="['bin-icon', 'ink-legend-item', { selected: selectedBin === INK_FAIL_BIN && !isTransferFilterActive }]"
              @click="toggleBinHighlight(INK_FAIL_BIN)">
              <span class="bin-dot" :style="{ background: INK_FAIL_COLOR }"></span>
              <span>Bin60_inkfail({{ inkFailCount }})</span>
            </div>
            <div v-for="b in failBins" :key="b.bin_number"
              :class="['bin-icon', { selected: selectedBin === b.bin_number && !isTransferFilterActive }]"
              @click="toggleBinHighlight(b.bin_number)">
              <span class="bin-dot" :style="{ background: getBinColor(b.bin_number) }"></span>
              <span>Bin{{ b.bin_number }}({{ b.all_site_count }})</span>
            </div>
          </div>
        </div>
      </div>

      <!-- 中：Yield Plot -->
      <div class="chart-section" v-if="options.show_yield_plot">
        <div class="section-title">Yield Plot</div>
        <canvas ref="yieldPlotCanvas" width="400" height="400"
          style="width:400px;height:400px"></canvas>
      </div>

      <!-- 右：Fail Bin Analysis -->
      <div class="chart-section" v-if="options.show_fail_bin">
        <div class="section-title">Fail Bin Analysis</div>
        <div ref="failBinChartRef" style="width:100%;height:400px"></div>
      </div>
    </div>

    <!-- 复测分析（折叠） -->
    <div class="retest-section" v-if="hasCoords && lotInfo?.data_type === 'CP'">
      <div class="retest-header" @click="retestExpanded = !retestExpanded">
        <span>复测分析</span>
        <span>{{ retestExpanded ? '▲' : '▼' }}</span>
      </div>
      <div v-if="retestExpanded && retestData">
        <!-- 总计统计 -->
        <div class="retest-totals">
          <span class="total-item pass">✅ Fail→Pass: {{ retestData.totals.fail_to_pass }}个</span>
          <span class="total-item fail">❌ Pass→Fail: {{ retestData.totals.pass_to_fail }}个</span>
          <span class="total-item change">🔄 Fail→Fail(换Bin): {{ retestData.totals.fail_to_fail_change ?? retestData.totals.fail_to_fail }}个</span>
          <span class="total-item same" v-if="retestData.totals.fail_to_fail_same != null">➖ Fail不变: {{ retestData.totals.fail_to_fail_same }}个</span>
          <span class="total-item same">➖ Pass→Pass: {{ retestData.totals.pass_to_pass }}个</span>
          <span class="total-item">总复测Die: {{ retestData.totals.total_retest_dies }}个</span>
          <span
            v-if="(retestData.totals?.unretested_fail ?? 0) > 0"
            class="total-item warn unretested-badge"
            @click="unretestedExpanded = !unretestedExpanded"
            :title="unretestedExpanded ? '点击收起未复测Fail详情' : '点击展开未复测Fail分布与坐标明细'"
          >
            ⚠️ 未复测Fail: {{ retestData.totals.unretested_fail }}个<template v-if="unretestedSummaryText"> ({{ unretestedSummaryText }})</template>
            <span class="unretested-toggle">{{ unretestedExpanded ? '▲' : '▼' }}</span>
          </span>
        </div>

        <!-- 未复测Fail详情（折叠） -->
        <div v-if="unretestedExpanded && (retestData.unretested_summary?.length || 0) > 0" class="unretested-panel">
          <div class="retest-tables">
            <div class="retest-table-wrap">
              <div class="table-title unretested-panel-title">未复测Fail Bin汇总（仅测试1次）</div>
              <table class="retest-table">
                <thead>
                  <tr>
                    <th>Bin</th>
                    <th>Bin名称</th>
                    <th>数量</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="u in retestData.unretested_summary" :key="u.bin" class="row-warn">
                    <td>Bin{{ u.bin }}</td>
                    <td>{{ getBinName(u.bin) }}</td>
                    <td>{{ u.count }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="retest-table-wrap">
              <div class="table-title unretested-panel-title">未复测Fail坐标明细（共 {{ retestData.unretested_details?.length || 0 }} 条）</div>
              <div style="max-height:220px;overflow-y:auto">
                <table class="retest-table">
                  <thead>
                    <tr>
                      <th>X</th>
                      <th>Y</th>
                      <th>Site</th>
                      <th>Bin</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="d in retestData.unretested_details" :key="`unretest-${d.x}-${d.y}`">
                      <td>{{ d.x }}</td>
                      <td>{{ d.y }}</td>
                      <td>Site{{ d.site }}</td>
                      <td>Bin{{ d.bin }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>

        <!-- 转移汇总表 -->
        <div class="retest-tables">
          <div class="retest-table-wrap">
            <div class="table-title">
              <span>Bin转移汇总</span>
              <span v-if="detailCoordFilter" class="filter-tip">
                (坐标联动 {{ detailCoordFilter.x }},{{ detailCoordFilter.y }})
                <a href="javascript:;" class="clear-link" @click="clearDetailFilter">显示全部</a>
              </span>
              <span v-else-if="(summaryFilterFrom != null && summaryFilterFrom !== '') || (summaryFilterTo != null && summaryFilterTo !== '')" class="filter-tip">
                (已筛选: {{ filteredRetestSummary.length }}/{{ sortedRetestSummary.length }})
                <a href="javascript:;" class="clear-link" @click="clearSummaryFilter">重置</a>
              </span>
            </div>
            <table class="retest-table">
              <thead>
                <tr>
                  <th class="sortable" @click="toggleRetestSort('from_bin')">
                    首次Bin
                    <span>{{ retestSortKey === 'from_bin' ? (retestSortDir === 'asc' ? '↑' : '↓') : '↕' }}</span>
                  </th>
                  <th>转移到</th>
                  <th class="sortable" @click="toggleRetestSort('count')">
                    数量
                    <span>{{ retestSortKey === 'count' ? (retestSortDir === 'asc' ? '↑' : '↓') : '↕' }}</span>
                  </th>
                  <th>状态</th>
                </tr>
                <tr class="filter-row">
                  <th>
                    <input
                      type="number"
                      v-model="summaryFilterFrom"
                      placeholder="筛选Bin"
                      class="retest-input-filter"
                      @click.stop
                    />
                  </th>
                  <th>
                    <input
                      type="number"
                      v-model="summaryFilterTo"
                      placeholder="筛选Bin"
                      class="retest-input-filter"
                      @click.stop
                    />
                  </th>
                  <th></th>
                  <th>
                    <button
                      v-if="(summaryFilterFrom != null && summaryFilterFrom !== '') || (summaryFilterTo != null && summaryFilterTo !== '')"
                      class="mini-clear-btn"
                      @click.stop="clearSummaryFilter"
                      title="清空筛选"
                    >清空</button>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="filteredRetestSummary.length === 0">
                  <td colspan="4" style="color: #999; padding: 12px;">无匹配的Bin转移数据</td>
                </tr>
                <tr v-else v-for="s in filteredRetestSummary" :key="`${s.from_bin}-${s.to_bin}`"
                  :class="[directionClass(s.direction, s.no_change), { 'row-selected': isTransferSelected(s) }]">
                  <td>Bin{{ s.from_bin }}</td>
                  <td>Bin{{ s.to_bin }}</td>
                  <td>{{ s.count }}</td>
                  <td>
                    <div class="status-cell">
                      <span>{{ directionLabel(s.direction, s.no_change) }}</span>
                      <button
                        class="filter-detail-btn"
                        :class="{ active: isTransferSelected(s) }"
                        @click.stop="filterDetailsBySummary(s)"
                        :title="isTransferSelected(s) ? '点击取消明细筛选' : '在右侧明细中仅显示此Bin转移'"
                      >
                        {{ isTransferSelected(s) ? '✓ 已筛选' : '查看明细' }}
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- 逐坐标明细表 -->
          <div class="retest-table-wrap">
            <div class="table-title">
              <span>逐坐标明细（共 {{ filteredRetestDetails.length }} 条）</span>
              <span v-if="detailCoordFilter" class="filter-tip">
                (坐标联动 {{ detailCoordFilter.x }},{{ detailCoordFilter.y }})
                <a href="javascript:;" class="clear-link" @click="clearDetailFilter">显示全部</a>
              </span>
              <span v-else-if="(detailFilterFirst != null && detailFilterFirst !== '') || (detailFilterLast != null && detailFilterLast !== '')" class="filter-tip">
                (已筛选
                <template v-if="detailFilterFirst != null && detailFilterFirst !== ''">首次: Bin{{ detailFilterFirst }}</template>
                <template v-if="detailFilterLast != null && detailFilterLast !== ''"> 末次: Bin{{ detailFilterLast }}</template>)
                <a href="javascript:;" class="clear-link" @click="clearDetailFilter">显示全部</a>
              </span>
            </div>
            <div style="max-height:300px;overflow-y:auto">
              <table class="retest-table">
                <thead>
                  <tr>
                    <th>X</th><th>Y</th><th>首次Site</th><th>首次Bin</th><th>末次Site</th><th>末次Bin</th><th>复测次数</th><th>Site变化</th><th>前后失效数据对比</th>
                  </tr>
                  <tr class="filter-row">
                    <th></th><th></th><th></th>
                    <th>
                      <input
                        type="number"
                        v-model="detailFilterFirst"
                        placeholder="筛选Bin"
                        class="retest-input-filter"
                        @click.stop
                      />
                    </th>
                    <th></th>
                    <th>
                      <input
                        type="number"
                        v-model="detailFilterLast"
                        placeholder="筛选Bin"
                        class="retest-input-filter"
                        @click.stop
                      />
                    </th>
                    <th></th>
                    <th>
                      <button
                        v-if="(detailFilterFirst != null && detailFilterFirst !== '') || (detailFilterLast != null && detailFilterLast !== '')"
                        class="mini-clear-btn"
                        @click.stop="clearDetailFilter"
                        title="清空明细筛选"
                      >清空</button>
                    </th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="filteredRetestDetails.length === 0">
                    <td colspan="9" style="color: #999; padding: 12px;">无匹配的坐标明细</td>
                  </tr>
                  <tr v-else v-for="d in filteredRetestDetails" :key="`${d.x}-${d.y}`"
                    :class="directionClass(getDirection(d.first_bin, d.last_bin), d.first_bin === d.last_bin)">
                    <td>{{ d.x }}</td>
                    <td>{{ d.y }}</td>
                    <td>Site{{ d.first_site }}</td>
                    <td>Bin{{ d.first_bin }}</td>
                    <td>Site{{ d.last_site }}</td>
                    <td>Bin{{ d.last_bin }}</td>
                    <td>{{ d.retest_count }}</td>
                    <td>{{ d.site_changed ? '✓' : '' }}</td>
                    <td>
                      <button
                        class="fail-compare-btn"
                        :class="{ active: failCompare.visible && failCompare.x === d.x && failCompare.y === d.y }"
                        @click.stop="openFailCompare(d)"
                        title="查看该坐标各次测试的失效数据对比"
                      >对比</button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- 失效数据对比明细（点击逐坐标明细"对比"后显示） -->
        <div v-if="failCompare.visible" class="fail-compare-panel">
          <div class="table-title fail-compare-title">
            <span>失效数据对比明细（X: {{ failCompare.x }}, Y: {{ failCompare.y }}）<template v-if="failCompare.runs.length > 0"> · 共 {{ failCompare.runs.length }} 次测试</template></span>
            <button type="button" class="fail-compare-close" @click="closeFailCompare" title="收起对比明细">×</button>
          </div>
          <div v-if="failCompare.loading" class="fail-compare-loading">加载中...</div>
          <div v-else-if="failCompare.runs.length === 0" class="fail-compare-loading">该坐标无测试记录</div>
          <div v-else class="fail-compare-runs">
            <div v-for="r in failCompare.runs" :key="r.run_index" class="fail-compare-run">
              <div class="fail-compare-run-title">
                <span class="fail-compare-run-tag">第{{ r.run_index }}次</span>
                <span>Site{{ r.site ?? '-' }}</span>
                <span>Bin{{ r.soft_bin ?? '-' }}</span>
                <span :class="r.pass ? 'fail-compare-pass' : 'fail-compare-fail'">{{ r.pass ? 'Pass' : 'Fail' }}</span>
                <span class="fail-compare-count">失效 {{ r.fails.length }} 项</span>
              </div>
              <table v-if="r.fails.length > 0" class="retest-table fail-compare-table">
                <thead>
                  <tr>
                    <th>编号</th><th>参数名</th><th>值</th><th>LL</th><th>UL</th><th>超限</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="f in r.fails" :key="f.item_name">
                    <td>{{ f.item_number ?? '-' }}</td>
                    <td class="fail-compare-name" :title="f.item_name">{{ f.item_name }}</td>
                    <td class="fail-compare-val">{{ fmtFailVal(f.value) }}</td>
                    <td>{{ f.lower_limit != null ? fmtFailVal(f.lower_limit) : '-' }}</td>
                    <td>{{ f.upper_limit != null ? fmtFailVal(f.upper_limit) : '-' }}</td>
                    <td>
                      <span :class="f.fail_type === 'over' ? 'fail-over' : 'fail-under'">{{ f.fail_type === 'over' ? '↑ 超上限' : '↓ 超下限' }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="fail-compare-nofail">无失效项（Pass）</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Bin详情弹窗 -->
    <div v-if="binDetailVisible" class="modal-overlay" @click.self="binDetailVisible = false">
      <div class="modal">
        <div class="modal-header">
          <span>Bin{{ binDetailNum }} - {{ binDetailName }} 分布</span>
          <span class="modal-close" @click="binDetailVisible = false">×</span>
        </div>
        <canvas ref="binDetailCanvas" width="500" height="500"
          style="width:500px;height:500px"></canvas>
      </div>
    </div>

    <!-- 上传 Bin Name 弹窗 -->
    <div v-if="uploadModalVisible" class="modal-overlay" @click.self="uploadModalVisible = false">
      <div class="modal" style="width: 620px; max-width: 90vw; border-radius: 8px; overflow: hidden; padding: 0; box-shadow: 0 8px 30px rgba(0,0,0,0.15);">
        <div class="modal-header" style="background: #fafafa; padding: 14px 20px; margin-bottom: 0; border-bottom: 1px solid #f0f0f0;">
          <span style="font-size: 15px; font-weight: 600; color: #333;">📝 上传 Bin Name 文本</span>
          <span class="modal-close" @click="uploadModalVisible = false" style="font-size: 20px;">×</span>
        </div>
        <div class="modal-body" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; text-align: left;">
          <div style="font-size: 12px; color: #555; line-height: 1.6; background: #e6f7ff; border: 1px solid #91d5ff; padding: 10px 14px; border-radius: 6px;">
            请粘贴包含 Bin Name 的文本。系统将自动解析出 Bin 序号和对应名称，并自动将其保存为该<b>程序名（{{ lotInfo?.program || '-' }}）</b>的全局模板映射。后续同名程序的 Lot 数据在上传时将自动套用这些 Bin 名字！
            <div style="margin-top: 6px; font-weight: 600; color: #0050b3;">支持以下两种格式示例（复制整段粘贴即可）：</div>
            <div style="background: rgba(255,255,255,0.8); border: 1px dashed #adc6ff; padding: 6px 12px; border-radius: 4px; font-family: monospace; margin-top: 4px; font-size: 11px; color: #333;">
              格式一：SBin[9] &nbsp; ILKG_ENB_6P5_AMR__Fail &nbsp; 0 &nbsp; 0.00% &nbsp; 9<br/>
              格式二：19 &nbsp; &nbsp; F &nbsp; &nbsp; TA01_BG_bef &nbsp; &nbsp; &nbsp; &nbsp; &nbsp; &nbsp; &nbsp; &nbsp; &nbsp; &nbsp;80 &nbsp; &nbsp; 1.34
            </div>
          </div>
          <textarea
            v-model="pastedText"
            placeholder="请类似于 txt 页面，将包含 sbin 序号和名字的内容粘贴到这里..."
            style="width: 100%; height: 260px; padding: 12px; border: 1px solid #d9d9d9; border-radius: 6px; font-family: monospace; font-size: 12px; resize: vertical; outline: none; box-sizing: border-box; transition: border-color 0.2s;"
            onfocus="this.style.borderColor='#40a9ff'"
            onblur="this.style.borderColor='#d9d9d9'"
          ></textarea>
          <div style="display: flex; justify-content: flex-end; gap: 12px; margin-top: 4px;">
            <button class="modal-btn cancel" @click="uploadModalVisible = false">取消</button>
            <button class="modal-btn confirm" @click="handleApplyBinNames" :disabled="!pastedText.trim()">确定更新</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import * as echarts from 'echarts'
import api from '@/api'
import ExcelJS from 'exceljs'
import { saveAs } from 'file-saver'
import { fmtDateTz } from '@/utils/dateUtils'

const route = useRoute()
const router = useRouter()
const lotId = ref(Number(route.params.id))

const openParamAnalysis = () => {
  const url = router.resolve(`/lot/${lotId.value}`).href
  window.open(url, '_blank')
}

const binMapCanvas = ref<HTMLCanvasElement>()
const binMapTooltipEl = ref<HTMLDivElement | null>(null)
const binCoordTooltipEl = ref<HTMLDivElement | null>(null)
const mapCoordX = ref<string | number>('')
const mapCoordY = ref<string | number>('')
const mapCoordError = ref('')
const locatedCoord = ref<{ x: number; y: number } | null>(null)
const yieldPlotCanvas = ref<HTMLCanvasElement>()
const failBinChartRef = ref<HTMLElement>()
const binDetailCanvas = ref<HTMLCanvasElement>()
let failBinChart: echarts.ECharts | null = null

// Bin Map hover state
let binMapDies: {
  px: number
  py: number
  width: number
  height: number
  x: number
  y: number
  bin: number
  site: number
  transferInfo?: any
  isBackground?: boolean
  isInkFail?: boolean
  originalBin?: number
  inkRules?: string[]
}[] = []

const INK_FAIL_BIN = 60
const INK_FAIL_COLOR = '#9c36b5'

const lotInfo = ref<any>(null)
const binData = ref<any>({ bins: [], sites: [], all_sites: [] })
const allSites = ref<number[]>([])
const passBins = ref<number[]>([])
const selectedBin = ref<number | null>(null)
const binSortOrder = ref<'asc' | 'desc' | ''>('')
const retestData = ref<any>(null)
const retestExpanded = ref(false)
const unretestedExpanded = ref(false)

const unretestedSummaryText = computed(() => {
  const list = retestData.value?.unretested_summary
  if (!Array.isArray(list) || list.length === 0) return ''
  const top = list.slice(0, 3).map((u: any) => `Bin${u.bin}: ${u.count}`).join(', ')
  return list.length > 3 ? `${top} 等${list.length}个Bin` : top
})

function getBinName(binNum: number): string {
  const found = binData.value?.bins?.find((b: any) => Number(b.bin_number) === Number(binNum))
  return found?.bin_name || '-'
}
const hasCoords = ref(false)
const binDetailVisible = ref(false)
const binDetailNum = ref(0)
const binDetailName = ref('')
const mapCache = ref<any[]>([])
const uploadModalVisible = ref(false)
const pastedText = ref('')

// Ink 规则状态（默认关闭，不含 Ink）
const availableInkRules = ref<any[]>([])
const selectedInkRuleId = ref<string>('chipmore')
const inkRuleActive = ref<boolean>(false)
const inkLoading = ref<boolean>(false)
const inkPreviewData = ref<any>(null)

const inkFailCount = computed(() => {
  if (!inkRuleActive.value || !inkPreviewData.value) return 0
  return Number(inkPreviewData.value.ink_fail_count ?? 0)
})

const activeInkRuleLabel = computed(() => {
  const found = availableInkRules.value.find((r: any) => r.rule_id === selectedInkRuleId.value)
  return found?.name || inkPreviewData.value?.rule_name || selectedInkRuleId.value || 'Chipmore'
})

const inkedCoordMap = computed(() => {
  const map = new Map<string, { original_bin: number; rules: string[] }>()
  if (!inkRuleActive.value || !inkPreviewData.value?.inked_coords) return map
  for (const item of inkPreviewData.value.inked_coords) {
    map.set(`${item.x},${item.y}`, {
      original_bin: item.original_bin,
      rules: item.rules || [],
    })
  }
  return map
})

const inkBreakdownText = computed(() => {
  if (!inkRuleActive.value || !inkPreviewData.value) return ''
  const breakdown = inkPreviewData.value.rule_breakdown || {}
  const activeParts = Object.entries(breakdown)
    .filter(([, cnt]) => Number(cnt) > 0)
    .map(([name, cnt]) => `${name}: ${cnt}`)
  if (activeParts.length === 0) {
    return `${activeInkRuleLabel.value} 规则：当前晶圆无命中`
  }
  return `${activeInkRuleLabel.value} 规则 (${activeParts.join(' / ')})`
})

const options = ref({
  data_range: 'final',
  selected_sites: [] as number[],
  rotate: '0',
  show_yield_plot: false,
  show_fail_bin: false,
})

const siteDisplayMode = ref<'default' | 'only_all' | 'custom'>('default')
const customSelectedSites = ref<number[]>([])

const isAllSiteChecked = computed(() => {
  return siteDisplayMode.value === 'default' || siteDisplayMode.value === 'only_all'
})

function isSiteChecked(s: number) {
  if (siteDisplayMode.value === 'default') return true
  if (siteDisplayMode.value === 'only_all') return false
  return customSelectedSites.value.includes(s)
}

const displayedSites = computed(() => {
  if (siteDisplayMode.value === 'default') {
    return allSites.value
  }
  if (siteDisplayMode.value === 'only_all') {
    return []
  }
  return customSelectedSites.value
})

const showAllSiteColumn = computed(() => {
  return siteDisplayMode.value === 'default' || siteDisplayMode.value === 'only_all'
})

function getSitesParam(): string {
  if (siteDisplayMode.value === 'custom' && customSelectedSites.value.length > 0) {
    return customSelectedSites.value.join(',')
  }
  return 'all'
}

const MAP_ROTATE_KEY_PREFIX = 'ate_map_rotate_'

function productMapRotateKey() {
  const program = lotInfo.value?.program || ''
  const name = String(program).trim()
  if (!name) return ''
  const idx = name.indexOf('_')
  return MAP_ROTATE_KEY_PREFIX + (idx > 0 ? name.slice(0, idx) : name)
}

function loadMapRotate() {
  const key = productMapRotateKey()
  if (!key) return '0'
  const saved = localStorage.getItem(key)
  return saved === '90' || saved === '180' || saved === '270' ? saved : '0'
}

function saveMapRotate() {
  const key = productMapRotateKey()
  if (key) localStorage.setItem(key, options.value.rotate)
}

function onMapRotateChange() {
  saveMapRotate()
  renderBinMap()
}

const BIN_COLORS: Record<number, string> = {}
const FAIL_COLORS = [
  '#ff6b6b', '#4dabf7', '#ffd43b', '#e599f7', '#74c0fc',
  '#ffa94d', '#da77f2', '#ff8787', '#339af0', '#fcc419',
  '#cc5de8', '#22b8cf', '#ff922b', '#845ef7', '#f06595', '#66d9e8'
]



function getBinColor(binNum: number): string {
  if (binNum === INK_FAIL_BIN && inkRuleActive.value) return INK_FAIL_COLOR
  if (isPassBin(binNum)) return '#69db7c'
  if (!BIN_COLORS[binNum]) {
    const idx = Object.keys(BIN_COLORS).length % FAIL_COLORS.length
    BIN_COLORS[binNum] = FAIL_COLORS[idx] as string
  }
  return BIN_COLORS[binNum] as string
}

function isPassBin(binNum: number): boolean {
  return passBins.value.includes(binNum)
}

const showUploadBinNameBtn = computed(() => {
  if (!binData.value?.bins) return false
  const bin1 = binData.value.bins.find((b: any) => b.bin_number === 1)
  return bin1 ? bin1.bin_name === 'Bin1' : false
})

const failBins = computed(() => {
  if (!binData.value?.bins) return []
  return binData.value.bins
    .filter((b: any) => !isPassBin(b.bin_number))
    .sort((a: any, b: any) => b.all_site_count - a.all_site_count)
})

const sortedBins = computed(() => {
  if (!binData.value?.bins) return []
  let bins = binData.value.bins.filter(b => b.all_site_count > 0)
  
  if (binSortOrder.value === 'desc') {
    bins.sort((a, b) => b.all_site_count - a.all_site_count)
  } else if (binSortOrder.value === 'asc') {
    bins.sort((a, b) => a.all_site_count - b.all_site_count)
  } else {
    bins.sort((a, b) => a.bin_number - b.bin_number)
  }
  return bins
})

function toggleBinSort() {
  if (binSortOrder.value === '') {
    binSortOrder.value = 'desc'
  } else if (binSortOrder.value === 'desc') {
    binSortOrder.value = 'asc'
  } else {
    binSortOrder.value = ''
  }
}

function toggleAllSite() {
  if (siteDisplayMode.value === 'default') {
    // 默认状态下点击ALL -> 切换为只显示ALL
    siteDisplayMode.value = 'only_all'
    customSelectedSites.value = []
  } else if (siteDisplayMode.value === 'only_all') {
    // 只显示ALL状态下点击ALL -> 恢复为默认状态
    siteDisplayMode.value = 'default'
    customSelectedSites.value = []
  } else {
    // 自定义Site状态（如选中了Site2/Site3）下点击ALL -> 回到默认状态（所有site/all全部显示）
    siteDisplayMode.value = 'default'
    customSelectedSites.value = []
  }
  refreshAll()
}

function toggleSite(site: number) {
  if (siteDisplayMode.value === 'default' || siteDisplayMode.value === 'only_all') {
    // 默认或仅ALL状态下点击某Site -> 自动取消ALL及所有其他Site，仅选中该Site
    siteDisplayMode.value = 'custom'
    customSelectedSites.value = [site]
  } else {
    // 自定义Site状态下增加/移除勾选
    const idx = customSelectedSites.value.indexOf(site)
    if (idx >= 0) {
      customSelectedSites.value.splice(idx, 1)
    } else {
      customSelectedSites.value.push(site)
      customSelectedSites.value.sort((a, b) => a - b)
    }
    // 所有选中的Site都取消勾选时，自动恢复到默认状态
    if (customSelectedSites.value.length === 0) {
      siteDisplayMode.value = 'default'
    }
  }
  refreshAll()
}

function getSitePass(site: number) {
  return binData.value.bins
    .filter((b: any) => isPassBin(b.bin_number))
    .reduce((sum: number, b: any) => sum + (b.sites[`site${site}`]?.count ?? 0), 0)
}
function getSiteFail(site: number) {
  return binData.value.bins
    .filter((b: any) => !isPassBin(b.bin_number))
    .reduce((sum: number, b: any) => sum + (b.sites[`site${site}`]?.count ?? 0), 0)
}
function getSiteTotal(site: number) {
  return binData.value.bins
    .reduce((sum: number, b: any) => sum + (b.sites[`site${site}`]?.count ?? 0), 0)
}
function getTotalPass() {
  return binData.value.bins
    .filter((b: any) => isPassBin(b.bin_number))
    .reduce((sum: number, b: any) => sum + b.all_site_count, 0)
}
function getEffectiveTotalPass() {
  const basePass = getTotalPass()
  if (!inkRuleActive.value) return basePass
  return Math.max(0, basePass - inkFailCount.value)
}
function getTotalFail() {
  return binData.value.bins
    .filter((b: any) => !isPassBin(b.bin_number))
    .reduce((sum: number, b: any) => sum + b.all_site_count, 0)
}
function getTotalAll() {
  return binData.value.bins.reduce((sum: number, b: any) => sum + b.all_site_count, 0)
}

function yieldColor(val: number) {
  if (!val) return {}
  if (val < 0.8) return { color: 'red' }
  if (val < 0.95) return { color: 'orange' }
  return { color: 'green' }
}

function formatDate(d: string) {
  return fmtDateTz(d) || '-'
}

// 复测汇总排序
const retestSortKey = ref<'from_bin' | 'count'>('count')
const retestSortDir = ref<'asc' | 'desc'>('desc')

const sortedRetestSummary = computed(() => {
  if (!retestData.value?.summary) return []
  return [...retestData.value.summary].sort((a, b) => {
    const dir = retestSortDir.value === 'asc' ? 1 : -1
    return (a[retestSortKey.value] - b[retestSortKey.value]) * dir
  })
})

function toggleRetestSort(key: 'from_bin' | 'count') {
  if (retestSortKey.value === key) {
    retestSortDir.value = retestSortDir.value === 'asc' ? 'desc' : 'asc'
  } else {
    retestSortKey.value = key
    retestSortDir.value = key === 'count' ? 'desc' : 'asc'
  }
}

// ── 复测分析筛选与联动 ──────────────────────────────────
const summaryFilterFrom = ref<number | string | null>(null)
const summaryFilterTo = ref<number | string | null>(null)

const detailFilterFirst = ref<number | string | null>(null)
const detailFilterLast = ref<number | string | null>(null)

// 坐标联动筛选（Bin Map 双击联动，三项内容仅显示该坐标）
const detailCoordFilter = ref<{ x: number; y: number } | null>(null)

const filteredRetestSummary = computed(() => {
  let list = sortedRetestSummary.value
  if (summaryFilterFrom.value !== null && summaryFilterFrom.value !== '') {
    const fromVal = Number(summaryFilterFrom.value)
    list = list.filter(s => s.from_bin === fromVal)
  }
  if (summaryFilterTo.value !== null && summaryFilterTo.value !== '') {
    const toVal = Number(summaryFilterTo.value)
    list = list.filter(s => s.to_bin === toVal)
  }
  // 坐标联动：汇总仅显示该坐标的首末Bin转移行（什么Bin转到什么Bin）
  if (detailCoordFilter.value) {
    const coordDetail = (retestData.value?.details || []).find(
      (d: any) => d.x === detailCoordFilter.value!.x && d.y === detailCoordFilter.value!.y
    )
    if (coordDetail) {
      list = list.filter(s => s.from_bin === coordDetail.first_bin && s.to_bin === coordDetail.last_bin)
    } else {
      list = []
    }
  }
  return list
})

const filteredRetestDetails = computed(() => {
  if (!retestData.value?.details) return []
  let list = retestData.value.details
  if (detailFilterFirst.value !== null && detailFilterFirst.value !== '') {
    const firstVal = Number(detailFilterFirst.value)
    list = list.filter((d: any) => d.first_bin === firstVal)
  }
  if (detailFilterLast.value !== null && detailFilterLast.value !== '') {
    const lastVal = Number(detailFilterLast.value)
    list = list.filter((d: any) => d.last_bin === lastVal)
  }
  // 坐标联动：明细仅显示该坐标
  if (detailCoordFilter.value) {
    list = list.filter((d: any) => d.x === detailCoordFilter.value!.x && d.y === detailCoordFilter.value!.y)
  }
  return list
})

function isTransferSelected(s: { from_bin: number; to_bin: number }): boolean {
  return (
    detailFilterFirst.value !== null &&
    detailFilterFirst.value !== '' &&
    Number(detailFilterFirst.value) === s.from_bin &&
    detailFilterLast.value !== null &&
    detailFilterLast.value !== '' &&
    Number(detailFilterLast.value) === s.to_bin
  )
}

const isTransferFilterActive = computed(() => {
  // 注意：坐标联动不触发转移视图，地图保持原本视图 + 聚光灯高亮双击的Die
  return (
    (detailFilterFirst.value !== null && detailFilterFirst.value !== '') ||
    (detailFilterLast.value !== null && detailFilterLast.value !== '')
  )
})

function filterDetailsBySummary(s: { from_bin: number; to_bin: number }) {
  if (isTransferSelected(s)) {
    detailFilterFirst.value = null
    detailFilterLast.value = null
  } else {
    // 用户手动点选转移行时解除坐标联动，按所选转移筛选
    if (detailCoordFilter.value) {
      detailCoordFilter.value = null
      closeFailCompare()
    }
    detailFilterFirst.value = s.from_bin
    detailFilterLast.value = s.to_bin
    nextTick(() => {
      const mapEl = binMapCanvas.value
      if (mapEl) {
        mapEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }
    })
  }
}

function clearDetailFilter() {
  detailFilterFirst.value = null
  detailFilterLast.value = null
  if (detailCoordFilter.value) {
    detailCoordFilter.value = null
    closeFailCompare()
    // 联动清除时同步清掉聚光灯高亮（detailCoordFilter 的 watch 会触发地图重绘）
    clearLocatedCoord(false)
  }
}

// ── 失效数据对比（逐坐标明细"对比"按钮） ──────────────────
const failCompare = ref<{
  visible: boolean
  loading: boolean
  x: number | null
  y: number | null
  runs: any[]
}>({ visible: false, loading: false, x: null, y: null, runs: [] })

function closeFailCompare() {
  failCompare.value.visible = false
}

async function openFailCompare(d: { x: number; y: number }) {
  // 点击同一坐标再次点击 = 收起
  if (failCompare.value.visible && failCompare.value.x === d.x && failCompare.value.y === d.y) {
    closeFailCompare()
    return
  }
  failCompare.value = {
    visible: true,
    loading: true,
    x: d.x,
    y: d.y,
    runs: [],
  }
  try {
    const res: any = await api.get(`/analysis/lot/${lotId.value}/coord_fail_compare`, {
      params: { x: d.x, y: d.y, sites: getSitesParam() }
    })
    // 加载期间目标坐标变化时丢弃过期响应
    if (failCompare.value.x === d.x && failCompare.value.y === d.y) {
      failCompare.value.runs = Array.isArray(res?.runs) ? res.runs : []
      failCompare.value.loading = false
    }
  } catch (e) {
    console.error('Failed to fetch coord fail compare:', e)
    failCompare.value.loading = false
  }
}

function fmtFailVal(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '-'
  if (Math.abs(val - Math.round(val)) < 1e-9) return String(Math.round(val))
  return val.toFixed(4)
}

// ── Bin Map 双击联动：复测分析三项内容聚焦该坐标 ──────────
function onBinMapDoubleClick(evt: MouseEvent) {
  const canvas = binMapCanvas.value
  if (!canvas || !binMapDies.length) return

  const rect = canvas.getBoundingClientRect()
  const scaleX = canvas.width / rect.width
  const scaleY = canvas.height / rect.height
  const mx = (evt.clientX - rect.left) * scaleX
  const my = (evt.clientY - rect.top) * scaleY

  let found: typeof binMapDies[number] | null = null
  for (const die of binMapDies) {
    if (mx >= die.px && mx <= die.px + die.width && my >= die.py && my <= die.py + die.height) {
      found = die
      break
    }
  }
  if (!found) return

  // 双击同一坐标 = 取消联动（clearDetailFilter 内会同步清聚光灯并重绘地图）
  if (detailCoordFilter.value && detailCoordFilter.value.x === found.x && detailCoordFilter.value.y === found.y) {
    clearDetailFilter()
    return
  }

  // 展开复测分析（watch 会自动懒加载 retestData，computed 随数据到达自动刷新）
  retestExpanded.value = true

  // 设置坐标联动：Bin筛选清空避免冲突，明细/汇总/失效对比均仅显示该坐标
  detailFilterFirst.value = null
  detailFilterLast.value = null
  detailCoordFilter.value = { x: found.x, y: found.y }

  // 回填坐标输入框并聚光灯高亮该Die
  mapCoordX.value = String(found.x)
  mapCoordY.value = String(found.y)
  mapCoordError.value = ''
  locatedCoord.value = { x: found.x, y: found.y }
  renderBinMap()

  // 同步加载该坐标的失效数据对比明细
  openFailCompare({ x: found.x, y: found.y })

  // 滚动到复测分析区域，便于查看联动结果
  nextTick(() => {
    const sectionEl = document.querySelector('.retest-section')
    if (sectionEl) {
      sectionEl.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  })
}

function clearSummaryFilter() {
  summaryFilterFrom.value = null
  summaryFilterTo.value = null
}

async function fetchLotInfo() {
  lotInfo.value = await api.get(`/analysis/lot/${lotId.value}/info`)
  options.value.rotate = loadMapRotate()
}

async function fetchBinData() {
  const sitesParam = getSitesParam()
  const data: any = await api.get(`/analysis/lot/${lotId.value}/bin_summary`, {
    params: { data_range: options.value.data_range, sites: sitesParam }
  })
  binData.value = data

  if (lotInfo.value?.data_type === "Summary" || (data.all_sites && data.all_sites.length === 0)) {
    if (allSites.value.length === 0) {
      allSites.value = [0]
    }
  } else if (allSites.value.length === 0 && data.all_sites?.length > 0) {
    allSites.value = data.all_sites
  }
}

async function fetchPassBins() {
  const data: any = await api.get(`/analysis/lot/${lotId.value}/bin_definitions`)
  passBins.value = data.pass_bins ?? [1, 2]
}

async function fetchMapData() {
  try {
    const sitesParam = getSitesParam()
    const mapData: any = await api.get(`/analysis/lot/${lotId.value}/wafer_bin_map`, {
      params: {
        data_range: options.value.data_range,
        sites: sitesParam
      }
    })
    mapCache.value = mapData.data ?? []
    hasCoords.value = mapData.has_map
  } catch (e) {
    mapCache.value = []
    hasCoords.value = false
  }
}

async function fetchRetestData() {
  if (!hasCoords.value) return
  const sitesParam = getSitesParam()
  try {
    retestData.value = await api.get(`/analysis/lot/${lotId.value}/retest_analysis`, {
      params: { sites: sitesParam }
    })
  } catch (e) {
    retestData.value = null
  }
}



async function fetchInkRules() {
  try {
    const res: any = await api.get('/analysis/ink_rules')
    availableInkRules.value = res?.rules ?? []
    if (res?.default_rule_id) {
      selectedInkRuleId.value = res.default_rule_id
    } else if (availableInkRules.value.length > 0) {
      selectedInkRuleId.value = availableInkRules.value[0].rule_id
    }
  } catch (e) {
    console.error('Failed to load ink rules', e)
    availableInkRules.value = [{ rule_id: 'chipmore', name: 'Chipmore', osat: 'Chipmore' }]
    selectedInkRuleId.value = 'chipmore'
  }
}

async function fetchInkPreview() {
  if (!hasCoords.value || !selectedInkRuleId.value) return
  inkLoading.value = true
  try {
    const res: any = await api.get(`/analysis/lot/${lotId.value}/ink_preview`, {
      params: {
        rule_id: selectedInkRuleId.value,
        data_range: options.value.data_range,
      }
    })
    inkPreviewData.value = res
  } catch (e) {
    console.error('Failed to evaluate ink rule', e)
    inkPreviewData.value = null
    inkRuleActive.value = false
    alert('Ink 规则计算失败，请检查数据或后台服务！')
  } finally {
    inkLoading.value = false
  }
}

async function toggleInkRule() {
  if (inkRuleActive.value) {
    inkRuleActive.value = false
    if (selectedBin.value === INK_FAIL_BIN) {
      selectedBin.value = null
    }
    renderBinMap()
    return
  }
  await fetchInkPreview()
  if (inkPreviewData.value) {
    inkRuleActive.value = true
    renderBinMap()
  }
}

async function onInkRuleSelectionChange() {
  if (inkRuleActive.value) {
    await fetchInkPreview()
    renderBinMap()
  }
}

async function refreshAll() {
  await fetchBinData()
  await fetchMapData()
  if (inkRuleActive.value) {
    await fetchInkPreview()
  }
  renderBinMap()
  if (options.value.show_yield_plot) renderYieldPlot()
  if (options.value.show_fail_bin) renderFailBinChart()
  if (retestExpanded.value) await fetchRetestData()
}

async function onDataRangeChange() {
  await refreshAll()
}

watch(retestExpanded, async (val) => {
  if (val && !retestData.value) {
    await fetchRetestData()
  }
})

watch([detailFilterFirst, detailFilterLast], () => {
  renderBinMap()
})

// 坐标联动变化时同步刷新地图（转移高亮/聚光灯）
watch(detailCoordFilter, () => {
  renderBinMap()
})

// ── Bin Map ───────────────────────────────────────────
function renderBinMap() {
  const canvas = binMapCanvas.value
  if (!canvas) return

  if (!mapCache.value.length) {
    const ctx = canvas.getContext('2d')
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height)
    return
  }

  // Site过滤
  let data = mapCache.value
  if (siteDisplayMode.value === 'custom' && customSelectedSites.value.length > 0 && customSelectedSites.value.length < allSites.value.length) {
    data = data.filter((d: any) => customSelectedSites.value.includes(d.site))
  }

  // 若开启 Ink 规则，则将命中的 Pass Die 映射为 Bin60 (bin60_inkfail)
  if (inkRuleActive.value && inkedCoordMap.value.size > 0) {
    const inkMap = inkedCoordMap.value
    data = data.map((d: any) => {
      const inkInfo = inkMap.get(`${d.x},${d.y}`)
      if (inkInfo) {
        return {
          ...d,
          bin: INK_FAIL_BIN,
          isInkFail: true,
          originalBin: inkInfo.original_bin,
          inkRules: inkInfo.rules,
        }
      }
      return d
    })
  }

  // 绑定鼠标事件（只绑定一次）
  if (!(canvas as any)._binMapBound) {
    canvas.onmousemove = onBinMapMouseMove
    canvas.onmouseleave = onBinMapMouseLeave
    canvas.ondblclick = onBinMapDoubleClick
    ;(canvas as any)._binMapBound = true
  }

  if (isTransferFilterActive.value) {
    const transferMap = new Map<string, any>()
    for (const item of filteredRetestDetails.value) {
      transferMap.set(`${item.x},${item.y}`, item)
    }
    drawBinMap(canvas, data, null, undefined, transferMap, locatedCoord.value)
  } else {
    drawBinMap(canvas, data, selectedBin.value, undefined, undefined, locatedCoord.value)
  }
  syncBinCoordTooltip()
}

function clearLocatedCoord(rerender = false) {
  locatedCoord.value = null
  mapCoordError.value = ''
  if (binCoordTooltipEl.value) {
    binCoordTooltipEl.value.style.display = 'none'
  }
  if (rerender) {
    renderBinMap()
  }
}

function locateBinDie() {
  const rawX = String(mapCoordX.value).trim()
  const rawY = String(mapCoordY.value).trim()

  if (rawX === '' || rawY === '') {
    clearLocatedCoord(true)
    return
  }

  const dieX = Number(rawX)
  const dieY = Number(rawY)
  if (!Number.isFinite(dieX) || !Number.isFinite(dieY)) {
    mapCoordError.value = '无此坐标'
    if (binCoordTooltipEl.value) binCoordTooltipEl.value.style.display = 'none'
    if (locatedCoord.value) {
      locatedCoord.value = null
      renderBinMap()
    }
    return
  }

  // If a legend Bin filter hides the target die, clear the filter and re-check across all dies
  if (selectedBin.value !== null && !binMapDies.some(d => d.x === dieX && d.y === dieY)) {
    selectedBin.value = null
    renderBinMap()
  }

  const matchedDie = binMapDies.find(d => d.x === dieX && d.y === dieY)
  if (!matchedDie) {
    mapCoordError.value = `无此坐标 (${dieX}, ${dieY})`
    if (binCoordTooltipEl.value) binCoordTooltipEl.value.style.display = 'none'
    if (locatedCoord.value) {
      locatedCoord.value = null
      renderBinMap()
    }
    return
  }

  mapCoordError.value = ''
  locatedCoord.value = { x: dieX, y: dieY }
  renderBinMap()
}

function buildBinDieTooltipHtml(found: typeof binMapDies[number]): string {
  if (found.transferInfo) {
    return `
      <div style="font-weight:600;margin-bottom:4px;color:#40a9ff;border-bottom:1px solid rgba(255,255,255,0.25);padding-bottom:3px">
        📍 转移坐标 (${found.x}, ${found.y})
      </div>
      <div style="margin:2px 0"><b>末次Bin:</b> Bin${found.transferInfo.last_bin} (Site ${found.transferInfo.last_site})</div>
      <div style="margin:2px 0"><b>首次Bin:</b> Bin${found.transferInfo.first_bin} (Site ${found.transferInfo.first_site})</div>
      <div style="margin:2px 0"><b>复测次数:</b> ${found.transferInfo.retest_count}</div>
      <div style="margin:2px 0"><b>Site切换:</b> ${found.transferInfo.site_changed ? '是' : '否'}</div>
    `
  }
  if (found.isBackground) {
    return `<div>X: ${found.x}, Y: ${found.y}</div><div style="color:#aaa;font-size:11px;">(非当前高亮转移Die)</div>`
  }
  if (found.isInkFail) {
    const rulesStr = (found.inkRules && found.inkRules.length > 0) ? found.inkRules.join(', ') : activeInkRuleLabel.value
    return `
      <div style="font-weight:600;color:#e599f7;margin-bottom:3px;">🎯 Bin60_inkfail (Ink)</div>
      <div>X: ${found.x}, Y: ${found.y}</div>
      <div>原始 Bin: Bin${found.originalBin} → Bin${INK_FAIL_BIN}</div>
      <div>Site: ${found.site}</div>
      <div style="font-size:11px;color:#ffd43b;margin-top:2px;">命中: ${rulesStr}</div>
    `
  }
  return `<div>X: ${found.x}, Y: ${found.y}</div><div>Bin: ${found.bin}</div><div>Site: ${found.site}</div>`
}

function syncBinCoordTooltip() {
  const canvas = binMapCanvas.value
  const tooltipEl = binCoordTooltipEl.value
  const coord = locatedCoord.value
  if (!tooltipEl) return
  if (!canvas || !coord) {
    tooltipEl.style.display = 'none'
    return
  }

  const die = binMapDies.find(d => d.x === coord.x && d.y === coord.y)
  if (die) {
    const rect = canvas.getBoundingClientRect()
    const scaleX = rect.width / canvas.width
    const scaleY = rect.height / canvas.height
    const centerX = (die.px + die.width / 2) * scaleX
    const centerY = (die.py + die.height / 2) * scaleY
    tooltipEl.innerHTML = buildBinDieTooltipHtml(die)
    tooltipEl.style.display = 'block'
    const tipW = tooltipEl.offsetWidth || 120
    const tipH = tooltipEl.offsetHeight || 60
    let tipX = centerX + 14
    let tipY = centerY + 14
    if (tipX + tipW > rect.width - 6) tipX = Math.max(6, centerX - tipW - 14)
    if (tipY + tipH > rect.height - 6) tipY = Math.max(6, centerY - tipH - 14)
    tooltipEl.style.left = tipX + 'px'
    tooltipEl.style.top = tipY + 'px'
  } else {
    tooltipEl.style.display = 'none'
  }
}

function applyRotation(x: number, y: number, minX: number, maxX: number, minY: number, maxY: number) {
  switch (options.value.rotate) {
    case '90':  return { x: maxY - y + minX, y: x - minX + minY }
    case '180': return { x: maxX - x + minX, y: maxY - y + minY }
    case '270': return { x: y - minY + minX, y: maxX - x + minY }
    default:    return { x, y }
  }
}

function drawBinMap(
  canvas: HTMLCanvasElement,
  data: any[],
  highlightBin: number | null,
  singleBin?: number,
  transferMap?: Map<string, any>,
  spotlightCoord?: { x: number; y: number } | null
) {
  const ctx = canvas.getContext('2d')
  if (!ctx || !data.length) return

  // 计算 min/max
  let minX = Infinity, maxX = -Infinity
  let minY = Infinity, maxY = -Infinity
  for (const d of data) {
    if (d.x < minX) minX = d.x
    if (d.x > maxX) maxX = d.x
    if (d.y < minY) minY = d.y
    if (d.y > maxY) maxY = d.y
  }

  const rotated = data.map(d => {
    const r = applyRotation(d.x, d.y, minX, maxX, minY, maxY)
    return { ...d, rx: r.x, ry: r.y }
  })

  let rMinX = Infinity, rMaxX = -Infinity
  let rMinY = Infinity, rMaxY = -Infinity
  for (const d of rotated) {
    if (d.rx < rMinX) rMinX = d.rx
    if (d.rx > rMaxX) rMaxX = d.rx
    if (d.ry < rMinY) rMinY = d.ry
    if (d.ry > rMaxY) rMaxY = d.ry
  }

  const W = canvas.width, H = canvas.height
  const margin = 50
  const centerX = W / 2
  const centerY = H / 2
  const radius = Math.min(W, H) / 2 - margin

  const gridW = rMaxX - rMinX + 1
  const gridH = rMaxY - rMinY + 1
  
  // 支持长方形 Die：分别计算 X 和 Y 方向的步长
  const dieW = (radius * 2) / gridW
  const dieH = (radius * 2) / gridH
  
  const offsetX = centerX - radius
  const offsetY = centerY - radius

  ctx.clearRect(0, 0, W, H)

  // 绘制 Wafer 背景圆
  ctx.beginPath()
  ctx.arc(centerX, centerY, radius + 2, 0, Math.PI * 2)
  ctx.fillStyle = '#fdfdfd'
  ctx.fill()
  ctx.strokeStyle = '#e0e0e0'
  ctx.lineWidth = 1
  ctx.stroke()

  // 绘制圆周边界
  ctx.beginPath()
  ctx.arc(centerX, centerY, radius, 0, Math.PI * 2)
  ctx.strokeStyle = '#cccccc'
  ctx.lineWidth = 2
  ctx.stroke()

  // 绘制 Notch (缺口) - 随旋转角度变化
  let notchX = centerX, notchY = centerY + radius
  let startAngle = Math.PI, endAngle = 0
  
  switch (options.value.rotate) {
    case '90':
      notchX = centerX - radius; notchY = centerY
      startAngle = 1.5 * Math.PI; endAngle = 0.5 * Math.PI
      break
    case '180':
      notchX = centerX; notchY = centerY - radius
      startAngle = 0; endAngle = Math.PI
      break
    case '270':
      notchX = centerX + radius; notchY = centerY
      startAngle = 0.5 * Math.PI; endAngle = 1.5 * Math.PI
      break
  }

  ctx.beginPath()
  ctx.arc(notchX, notchY, 12, startAngle, endAngle)
  ctx.fillStyle = '#ffffff'
  ctx.fill()
  ctx.strokeStyle = '#cccccc'
  ctx.stroke()

  const coordSet = new Set(rotated.map(d => `${d.rx},${d.ry}`))
  const isEdge = (rx: number, ry: number) =>
    !coordSet.has(`${rx-1},${ry}`) || !coordSet.has(`${rx+1},${ry}`) ||
    !coordSet.has(`${rx},${ry-1}`) || !coordSet.has(`${rx},${ry+1}`)

  // 记录die位置供hover检测与聚光灯高亮
  const isMainCanvas = canvas === binMapCanvas.value
  const drawItems: {
    d: any
    px: number
    py: number
    drawW: number
    drawH: number
    color: string
    isTransferDie: boolean
    currentDieTransferInfo: any
  }[] = []
  let locatedItem: typeof drawItems[number] | null = null

  if (isMainCanvas) {
    binMapDies = []
  }

  rotated.forEach(d => {
    const px = offsetX + (d.rx - rMinX) * dieW
    const py = offsetY + (d.ry - rMinY) * dieH

    let color = ''
    let isTransferDie = false
    let currentDieTransferInfo: any = null

    if (transferMap && transferMap.size > 0) {
      currentDieTransferInfo = transferMap.get(`${d.x},${d.y}`)
      if (currentDieTransferInfo) {
        isTransferDie = true
        // 坐标Bin按末次Bin来显示
        color = getBinColor(currentDieTransferInfo.last_bin)
      } else if (isEdge(d.rx, d.ry)) {
        color = 'rgba(180, 190, 205, 0.45)'
      } else {
        color = 'rgba(235, 238, 245, 0.55)'
      }
    } else if (highlightBin !== null) {
      if (d.bin === highlightBin) color = getBinColor(d.bin)
      else if (isEdge(d.rx, d.ry)) color = 'rgba(200,200,200,0.15)'
      else return
    } else if (singleBin !== undefined) {
      if (d.bin === singleBin) color = getBinColor(d.bin)
      else if (isEdge(d.rx, d.ry)) color = 'rgba(200,200,200,0.15)'
      else return
    } else {
      color = getBinColor(d.bin)
    }

    const drawW = Math.max(0.5, dieW - 0.2)
    const drawH = Math.max(0.5, dieH - 0.2)

    const item = { d, px, py, drawW, drawH, color, isTransferDie, currentDieTransferInfo }
    drawItems.push(item)
    if (spotlightCoord && d.x === spotlightCoord.x && d.y === spotlightCoord.y) {
      locatedItem = item
    }

    if (isMainCanvas) {
      binMapDies.push({
        px,
        py,
        width: dieW,
        height: dieH,
        x: d.x,
        y: d.y,
        bin: isTransferDie ? currentDieTransferInfo.last_bin : d.bin,
        site: isTransferDie ? (currentDieTransferInfo.last_site ?? d.site) : d.site,
        transferInfo: currentDieTransferInfo,
        isBackground: Boolean(transferMap && transferMap.size > 0 && !isTransferDie),
        isInkFail: Boolean(d.isInkFail),
        originalBin: d.originalBin,
        inkRules: d.inkRules,
      })
    }
  })

  const drawSingleDie = (item: typeof drawItems[number]) => {
    const { d, px, py, drawW, drawH, color, isTransferDie } = item
    ctx.fillStyle = color
    ctx.fillRect(px, py, drawW, drawH)

    if (isTransferDie) {
      // 给转移 Die 叠加深色边框高亮
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.8)'
      ctx.lineWidth = Math.max(1, Math.min(drawW, drawH) * 0.15)
      ctx.strokeRect(px, py, drawW, drawH)
    } else if (!transferMap && d.retest && options.value.data_range !== 'original') {
      ctx.fillStyle = 'rgba(0,0,0,0.25)'
      const cx = px + drawW / 2, cy = py + drawH / 2
      const arm = Math.min(drawW, drawH) * 0.35
      const thick = Math.max(1, Math.min(drawW, drawH) * 0.1)
      ctx.fillRect(cx - thick / 2, cy - arm, thick, arm * 2)
      ctx.fillRect(cx - arm, cy - thick / 2, arm * 2, thick)
    }
  }

  // 聚光灯模式（与参数页面 Wafer Map 风格一致）：压暗其余 Die，仅目标 Die 全亮 + 白/红双色加粗边框
  const hasSpotlight = locatedItem !== null
  if (hasSpotlight) {
    ctx.save()
    ctx.globalAlpha = 0.25
  }
  drawItems.forEach(item => {
    if (hasSpotlight && item === locatedItem) return
    drawSingleDie(item)
  })
  if (hasSpotlight) {
    ctx.restore()
  }

  if (locatedItem) {
    const ld = locatedItem as typeof drawItems[number]
    drawSingleDie(ld)

    const cx = ld.px + dieW / 2
    const cy = ld.py + dieH / 2
    const boxW = Math.max(dieW + 4, 10)
    const boxH = Math.max(dieH + 4, 10)
    const bx = cx - boxW / 2
    const by = cy - boxH / 2

    ctx.save()
    ctx.strokeStyle = '#ffffff'
    ctx.lineWidth = 4
    ctx.strokeRect(bx, by, boxW, boxH)
    ctx.strokeStyle = '#ff1f1f'
    ctx.lineWidth = 2
    ctx.strokeRect(bx, by, boxW, boxH)
    ctx.restore()
  }

  // 坐标标注
  ctx.fillStyle = '#999'
  const fontSize = Math.max(8, Math.min(10, Math.min(dieW, dieH) * 0.8))
  ctx.font = `${fontSize}px sans-serif`
  ctx.textAlign = 'center'
  
  const xStep = Math.max(1, Math.ceil(gridW / 15))
  for (let rx = rMinX; rx <= rMaxX; rx += xStep) {
    ctx.fillText(String(rx), offsetX + (rx - rMinX) * dieW + dieW / 2, offsetY - 10)
    ctx.fillText(String(rx), offsetX + (rx - rMinX) * dieW + dieW / 2, offsetY + radius * 2 + 15)
  }
  
  ctx.textAlign = 'right'
  ctx.textBaseline = 'middle'
  const yStep = Math.max(1, Math.ceil(gridH / 15))
  for (let ry = rMinY; ry <= rMaxY; ry += yStep) {
    ctx.fillText(String(ry), offsetX - 10, offsetY + (ry - rMinY) * dieH + dieH / 2)
  }
}

// ── Bin Map Tooltip ────────────────────────────────────
function onBinMapMouseMove(evt: MouseEvent) {
  const canvas = binMapCanvas.value
  const tooltipEl = binMapTooltipEl.value
  if (!canvas || !tooltipEl || !binMapDies.length) return

  const rect = canvas.getBoundingClientRect()
  const scaleX = canvas.width / rect.width
  const scaleY = canvas.height / rect.height
  const mx = (evt.clientX - rect.left) * scaleX
  const my = (evt.clientY - rect.top) * scaleY

  let found = null
  for (const die of binMapDies) {
    if (mx >= die.px && mx <= die.px + die.width && my >= die.py && my <= die.py + die.height) {
      found = die
      break
    }
  }

  if (found) {
    // 悬停在当前已定位高亮的 Die 上时隐藏 hover 浮窗，避免与固定浮窗重叠
    if (locatedCoord.value && found.x === locatedCoord.value.x && found.y === locatedCoord.value.y) {
      tooltipEl.style.display = 'none'
      return
    }
    tooltipEl.innerHTML = buildBinDieTooltipHtml(found)
    tooltipEl.style.display = 'block'
    tooltipEl.style.left = (evt.offsetX + 14) + 'px'
    tooltipEl.style.top = (evt.offsetY + 14) + 'px'
  } else {
    tooltipEl.style.display = 'none'
  }
}

function onBinMapMouseLeave() {
  const tooltipEl = binMapTooltipEl.value
  if (tooltipEl) tooltipEl.style.display = 'none'
}

// ── Yield Plot（12区域晶圆良率图）───────────────────────
function renderYieldPlot() {
  if (!options.value.show_yield_plot) return
  nextTick(() => {
    const canvas = yieldPlotCanvas.value
    if (!canvas || !mapCache.value.length) return

    const data = mapCache.value
  const xs = data.map(d => d.x), ys = data.map(d => d.y)
  const minX = Math.min(...xs), maxX = Math.max(...xs)
  const minY = Math.min(...ys), maxY = Math.max(...ys)
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2

  // 计算每个die到圆心的距离和角度
  const maxR = Math.max(...data.map(d => Math.sqrt((d.x - cx) ** 2 + (d.y - cy) ** 2)))

  // 3环 × 4象限 = 12区域
  const rings = 3, sectors = 4
  const zones: { pass: number, total: number }[][] = Array.from(
    { length: rings }, () => Array.from({ length: sectors }, () => ({ pass: 0, total: 0 }))
  )

  data.forEach(d => {
    const dx = d.x - cx, dy = d.y - cy
    const r = Math.sqrt(dx ** 2 + dy ** 2)
    const angle = Math.atan2(dy, dx)

    const ringIdx = Math.min(Math.floor(r / maxR * rings), rings - 1)
    const sectorIdx = Math.floor(((angle + Math.PI) / (2 * Math.PI)) * sectors) % sectors

    zones[ringIdx]![sectorIdx]!.total++
    if (isPassBin(d.bin)) zones[ringIdx]![sectorIdx]!.pass++
  })

  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const W = canvas.width, H = canvas.height
  const centerX = W / 2, centerY = H / 2
  const maxRadius = Math.min(W, H) / 2 - 20

  ctx.clearRect(0, 0, W, H)

  for (let ri = rings - 1; ri >= 0; ri--) {
    const outerR = maxRadius * (ri + 1) / rings
    const innerR = maxRadius * ri / rings

    for (let si = 0; si < sectors; si++) {
      const startAngle = (si / sectors) * 2 * Math.PI - Math.PI / 2
      const endAngle = ((si + 1) / sectors) * 2 * Math.PI - Math.PI / 2
      const zone = zones[ri]![si]!
      const yield_ = zone.total > 0 ? zone.pass / zone.total : 0

      // 颜色：低良率红→高良率绿
      const r = Math.round(255 * (1 - yield_))
      const g = Math.round(255 * yield_)
      ctx.fillStyle = `rgba(${r},${g},0,0.8)`

      ctx.beginPath()
      ctx.arc(centerX, centerY, outerR, startAngle, endAngle)
      ctx.arc(centerX, centerY, innerR, endAngle, startAngle, true)
      ctx.closePath()
      ctx.fill()
      ctx.strokeStyle = 'white'
      ctx.lineWidth = 1.5
      ctx.stroke()

      // 显示良率文字
      const midR = (innerR + outerR) / 2
      const midAngle = (startAngle + endAngle) / 2
      const tx = centerX + midR * Math.cos(midAngle)
      const ty = centerY + midR * Math.sin(midAngle)
      ctx.fillStyle = 'white'
      ctx.font = 'bold 11px sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText((yield_ * 100).toFixed(1) + '%', tx, ty)
    }
  }
  })
}

// ── Fail Bin 柱状图 ───────────────────────────────────
function renderFailBinChart() {
  if (!options.value.show_fail_bin) {
    if (failBinChart) {
      failBinChart.dispose()
      failBinChart = null
    }
    return
  }
  nextTick(() => {
    if (!failBinChartRef.value) return
    
    failBinChart = echarts.getInstanceByDom(failBinChartRef.value) as echarts.ECharts | null
    if (!failBinChart) {
      failBinChart = echarts.init(failBinChartRef.value)
    }
    
    // 获取失败的 Bin 并按数量降序排列 (Pareto)
    const failBinList = binData.value.bins.filter((b: any) => !isPassBin(b.bin_number))
    failBinList.sort((a: any, b: any) => b.all_site_count - a.all_site_count)
    
    // 计算累加百分比 (相对于总测试 Die 数，包含起始良率，最终累加至 100%)
    const totalDies = getTotalAll()
    const totalPass = getTotalPass()
    let cumulativeCount = totalPass // 初始累加量等于 Pass Die 数量 (即良率基数)

    const cumulativePctList = failBinList.map((b: any) => {
      cumulativeCount += b.all_site_count
      return totalDies > 0 ? (cumulativeCount / totalDies * 100).toFixed(2) : 0
    })

    failBinChart?.setOption({
      title: { text: 'Fail Bin Analysis (Pareto)', left: 'center', textStyle: { fontSize: 12 } },
      tooltip: { 
        trigger: 'axis',
        formatter: function (params: any) {
          let html = params[0].name + '<br/>';
          params.forEach((param: any) => {
            if (param.seriesType === 'bar') {
              html += `${param.marker} Count: ${param.value}<br/>`;
            } else if (param.seriesType === 'line') {
              html += `${param.marker} Cumulative Yield: ${param.value}%<br/>`;
            }
          });
          return html;
        }
      },
      legend: { data: ['Count', 'Cumulative Yield %'], bottom: 0 },
      xAxis: {
        type: 'category',
        data: failBinList.map((b: any) => `Bin${b.bin_number}\n${b.bin_name}`),
        axisLabel: { rotate: 45, fontSize: 10 }
      },
      yAxis: [
        { type: 'value', name: 'Count' },
        { type: 'value', name: 'Cumulative Yield (%)', min: (totalDies > 0 ? Math.floor(totalPass / totalDies * 100) : 0), max: 100, axisLabel: { formatter: '{value} %' } }
      ],
      series: [
        {
          name: 'Count',
          type: 'bar',
          data: failBinList.map((b: any) => b.all_site_count),
          itemStyle: { color: (params: any) => getBinColor(failBinList[params.dataIndex].bin_number) },
          label: { show: true, position: 'insideTop', fontSize: 10, color: '#000' }
        },
        {
          name: 'Cumulative Yield %',
          type: 'line',
          yAxisIndex: 1,
          data: cumulativePctList,
          itemStyle: { color: '#FF4500' },
          symbolSize: 6,
          label: { show: true, position: 'top', formatter: '{c}%', fontSize: 10 }
        }
      ]
    })
  })
}

function toggleBinHighlight(binNum: number) {
  clearLocatedCoord(false)
  if (isTransferFilterActive.value) {
    clearDetailFilter()
  }
  selectedBin.value = selectedBin.value === binNum ? null : binNum
  renderBinMap()
}

async function saveComment(bin: any) {
  try {
    await api.post(`/analysis/lot/${lotId.value}/bin_comment`, {
      bin_number: bin.bin_number,
      comment: bin.comment || ''
    })
  } catch (e) {
    console.error('Failed to save comment', e)
  }
}

async function handleApplyBinNames() {
  if (!pastedText.value.trim()) return

  const lines = pastedText.value.split('\n')
  const nameList: { bin_number: number; bin_name: string }[] = []
  const binMap: Record<number, string> = {}

  const addBinName = (binNum: number, name: string) => {
    const cleanName = name.trim()
    if (!Number.isInteger(binNum) || binNum < 0 || !cleanName) return
    if (binMap[binNum] !== undefined) {
      const existing = nameList.find(item => item.bin_number === binNum)
      if (existing) existing.bin_name = cleanName
    } else {
      nameList.push({ bin_number: binNum, bin_name: cleanName })
    }
    binMap[binNum] = cleanName
  }

  for (let line of lines) {
    line = line.trim()
    if (!line) continue

    // Format 1: SBin[9]   ILKG_ENB_6P5_AMR__Fail          0     0.00%   9
    const match1 = line.match(/^S?Bin\[(\d+)\]\s+(.*?)\s+(\d+)\s+([\d\.]+%)\s+(\d+)/i)
    if (match1) {
      const binNum = parseInt(match1[1] || '0', 10)
      const name = (match1[2] || '').trim()
      addBinName(binNum, name)
      continue
    }

    // Format 2: 19     F    TA01_BG_bef                    80       1.34
    // or 5     F    Open Test                       0
    const match2 = line.match(/^(\d+)\s+([A-Za-z])\s+(.*?)\s+(\d+)(?:\s+[\d\.]+)?$/)
    if (match2) {
      const binNum = parseInt(match2[1] || '0', 10)
      const name = (match2[3] || '').trim()
      addBinName(binNum, name)
      continue
    }

    // Format 3: 1 GOOD / 1\tGOOD / 1,GOOD
    const match3 = line.match(/^(\d+)[\t, ]+(.+?)\s*$/)
    if (match3) {
      const binNum = parseInt(match3[1] || '0', 10)
      const name = (match3[2] || '').trim()
      addBinName(binNum, name)
      continue
    }
  }

  if (nameList.length === 0) {
    alert('未解析到有效的 Bin Name 数据，请检查粘贴格式！')
    return
  }

  try {
    // 1. 发送至后端接口保存（同步写入 LOT 和 程序缓存）
    await api.post(`/analysis/lot/${lotId.value}/bin_names`, { names: nameList })

    // 2. 实时更新前端 reactive state
    if (binData.value && binData.value.bins) {
      binData.value.bins.forEach((b: any) => {
        if (binMap[b.bin_number] !== undefined) {
          b.bin_name = binMap[b.bin_number]
        }
      })
    }

    // 3. 重新绘制 fail bin 分析图和 wafer map
    if (options.value.show_fail_bin) {
      renderFailBinChart()
    }
    renderBinMap()

    uploadModalVisible.value = false
    pastedText.value = ''
    alert(`成功更新并保存了 ${nameList.length} 个 Bin 的名称！\n同程序的其他 Lot 也将自动调用此映射。`)
  } catch (e) {
    console.error('Failed to save bin names', e)
    alert('保存 Bin Name 失败，请检查网络或后台服务！')
  }
}

async function openBinDetail(binNum: number, binName: string) {
  binDetailNum.value = binNum
  binDetailName.value = binName
  binDetailVisible.value = true
  await nextTick()
  if (binDetailCanvas.value) {
    drawBinMap(binDetailCanvas.value, mapCache.value, null, binNum)
  }
}

// ── 复测分析辅助函数 ──────────────────────────────────
function getDirection(fb: number, lb: number): string {
  const fbPass = isPassBin(fb), lbPass = isPassBin(lb)
  if (fbPass && lbPass) return 'pass_pass'
  if (!fbPass && lbPass) return 'fail_pass'
  if (fbPass && !lbPass) return 'pass_fail'
  return 'fail_fail'
}

function directionClass(direction: string, noChange: boolean) {
  if (noChange) return 'row-same'
  if (direction === 'fail_pass') return 'row-improve'
  if (direction === 'pass_fail') return 'row-drop'
  if (direction === 'fail_fail') return 'row-change'
  return ''
}

function directionLabel(direction: string, noChange: boolean) {
  if (noChange) return '无变化'
  if (direction === 'fail_pass') return '✅ Fail→Pass'
  if (direction === 'pass_fail') return '❌ Pass→Fail'
  if (direction === 'fail_fail') return '🔄 Fail→Fail'
  return 'Pass→Pass'
}

async function handleExport() {
  if (!lotInfo.value) return

  const workbook = new ExcelJS.Workbook()
  workbook.creator = 'Chip ATE System'
  const sheet = workbook.addWorksheet('Bin Summary')

  // 1. 写头部信息 (Lot Info)
  const headerData = [
    ['Lot Information', ''],
    ['Name', lotInfo.value.filename || ''],
    ['Program', lotInfo.value.program || ''],
    ['Test Machine', lotInfo.value.test_machine || ''],
    ['Station Count', lotInfo.value.station_count || ''],
    ['Die Count', lotInfo.value.die_count || ''],
    ['Yield Rate', lotInfo.value.yield_rate ? (lotInfo.value.yield_rate * 100).toFixed(2) + '%' : '-'],
    ['Data Type', lotInfo.value.data_type || ''],
    ['Test Date', lotInfo.value.test_date ? fmtDateTz(lotInfo.value.test_date) : '']
  ]
  
  headerData.forEach(row => {
    sheet.addRow(row)
  })
  
  sheet.addRow([]) // 空行分隔

  // 2. 写表头
  const sites = displayedSites.value
  const tableHeader = ['Bin', 'Name', ...sites.map(s => `Site${s}`)]
  if (showAllSiteColumn.value) {
    tableHeader.push('All Site', '% of total')
  }
  tableHeader.push('Comment')
  const headerRow = sheet.addRow(tableHeader)
  headerRow.font = { bold: true, color: { argb: 'FFFFFFFF' } }
  headerRow.fill = {
    type: 'pattern',
    pattern: 'solid',
    fgColor: { argb: 'FF808080' } // 灰色背景
  }

  // 3. 写表格数据
  const bins = sortedBins.value
  bins.forEach((b: any) => {
    const rowData = [
      b.bin_number,
      b.bin_name,
      ...sites.map(s => b.sites[`site${s}`]?.count ?? 0),
    ]
    if (showAllSiteColumn.value) {
      rowData.push(b.all_site_count, (b.all_site_pct ?? 0).toFixed(2) + '%')
    }
    rowData.push(b.comment || '')
    const row = sheet.addRow(rowData)
    row.alignment = { horizontal: 'center', vertical: 'middle' };
    if (isPassBin(b.bin_number)) {
      row.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFE6FFE6' } } // 浅绿
    }
  })

  // 写 Summary 行 (Passes, Fails, [ink_fail], Sum)
  const passRowData: any[] = ['Passes', '', ...sites.map(s => getSitePass(s))]
  if (showAllSiteColumn.value) {
    passRowData.push(getEffectiveTotalPass(), (getTotalAll() > 0 ? (getEffectiveTotalPass() / getTotalAll() * 100).toFixed(2) + '%' : '-'))
  }
  passRowData.push('')
  const passRow = sheet.addRow(passRowData)
  passRow.font = { bold: true }
  
  const failRowData: any[] = ['Fails', '', ...sites.map(s => getSiteFail(s))]
  if (showAllSiteColumn.value) {
    failRowData.push(getTotalFail(), (getTotalAll() > 0 ? (getTotalFail() / getTotalAll() * 100).toFixed(2) + '%' : '-'))
  }
  failRowData.push('')
  const failRow = sheet.addRow(failRowData)
  failRow.font = { bold: true }

  if (inkRuleActive.value) {
    const inkRowData: any[] = ['ink_fail', 'Bin60', ...sites.map(() => '-')]
    if (showAllSiteColumn.value) {
      inkRowData.push(inkFailCount.value, (getTotalAll() > 0 ? (inkFailCount.value / getTotalAll() * 100).toFixed(2) + '%' : '-'))
    }
    inkRowData.push(inkBreakdownText.value)
    const inkRow = sheet.addRow(inkRowData)
    inkRow.font = { bold: true, color: { argb: 'FF722ED1' } }
    inkRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFF9F0FF' } }
  }
  
  const sumRowData: any[] = ['Sum', '', ...sites.map(s => getSiteTotal(s))]
  if (showAllSiteColumn.value) {
    sumRowData.push(getTotalAll(), '100.00%')
  }
  sumRowData.push('')
  const sumRow = sheet.addRow(sumRowData)
  sumRow.font = { bold: true }

  // 设置列宽
  sheet.columns.forEach(col => {
    col.width = 15
  })

  // 4. 添加 Map 图像和图例 (合成一张图)
  if (binMapCanvas.value && (displayedSites.value.length > 0 || showAllSiteColumn.value) && hasCoords.value) {
    // 获取需要显示的 Bin 图例
    const visibleBins = bins.filter((b: any) => {
      if (sites.length === 0) return b.all_site_count > 0
      return sites.reduce((sum, s) => sum + (b.sites[`site${s}`]?.count ?? 0), 0) > 0
    })

    const mapWidth = binMapCanvas.value.width
    const mapHeight = binMapCanvas.value.height
    
    // 图例占据的宽度
    const legendWidth = 220
    // 根据可见的 Bin 数量计算需要的高度
    const legendHeight = visibleBins.length * 20 + 40
    
    const compositeWidth = mapWidth + legendWidth
    const compositeHeight = Math.max(mapHeight, legendHeight)

    // 创建离屏 Canvas
    const offCanvas = document.createElement('canvas')
    offCanvas.width = compositeWidth
    offCanvas.height = compositeHeight
    const ctx = offCanvas.getContext('2d')

    if (ctx) {
      // 填充白色背景
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, compositeWidth, compositeHeight)

      // 左侧画 Map
      ctx.drawImage(binMapCanvas.value, 0, 0)

      // 右侧画图例
      const startX = mapWidth + 10
      let startY = 30
      ctx.font = '14px sans-serif'
      ctx.textAlign = 'left'
      ctx.textBaseline = 'middle'

      if (inkRuleActive.value) {
        ctx.beginPath()
        ctx.arc(startX + 6, startY, 5, 0, 2 * Math.PI)
        ctx.fillStyle = INK_FAIL_COLOR
        ctx.fill()

        ctx.fillStyle = '#722ed1'
        ctx.fillText(`Bin60_inkfail(${inkFailCount.value})`, startX + 16, startY)
        startY += 24
      }

      visibleBins.forEach((b: any) => {
        const currentCount = sites.reduce((sum, s) => sum + (b.sites[`site${s}`]?.count ?? 0), 0)
        const color = getBinColor(b.bin_number)

        // 画圆点
        ctx.beginPath()
        ctx.arc(startX + 6, startY, 5, 0, 2 * Math.PI)
        ctx.fillStyle = color
        ctx.fill()

        // 画文字
        ctx.fillStyle = '#333'
        ctx.fillText(`Bin${b.bin_number}(${currentCount})`, startX + 16, startY)

        startY += 24
      })

      // 将拼接后的 Canvas 转换为 Base64
      const mapDataUrl = offCanvas.toDataURL('image/png')
      
      // 向 Workbook 添加图片资源
      const imageId = workbook.addImage({
        base64: mapDataUrl,
        extension: 'png',
      })
      
      // 计算插入位置：在表格下方隔两行
      const imageStartRow = sheet.lastRow ? sheet.lastRow.number + 2 : 1
      
      // 在指定位置插入图片 (这里以单元格为基准放置)
      sheet.addImage(imageId, {
        tl: { col: 0.5, row: imageStartRow }, // 略微缩进，放在A列偏右
        ext: { width: compositeWidth, height: compositeHeight }    // 设置图片大小
      })
    }
  }

  // 5. 导出文件
  const buffer = await workbook.xlsx.writeBuffer()
  const blob = new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  const filename = `${lotInfo.value.filename || 'BinReport'}_${new Date().getTime()}.xlsx`
  saveAs(blob, filename)
}

function handleDocumentClick() {
  if (locatedCoord.value) {
    clearLocatedCoord(true)
  } else if (mapCoordError.value) {
    mapCoordError.value = ''
  }
}

onMounted(async () => {
  document.addEventListener('click', handleDocumentClick)
  await Promise.all([
    fetchLotInfo(),
    fetchPassBins(),
    fetchInkRules(),
  ])
  await fetchBinData()
  await fetchMapData()
  await nextTick()
  renderBinMap()
})

onUnmounted(() => {
  document.removeEventListener('click', handleDocumentClick)
})
</script>

<style scoped>
.bin-view {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px; /* 增加一点内边距 */
  padding-bottom: 20px;
  width: 100%;
}

.sticky-header {
  position: sticky;
  top: 0;
  z-index: 100;
  background: #f0f2f5;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 0;
  margin: -10px 0 0 0; /* 贴合顶部并抵消 padding */
}

.sortable {
  cursor: pointer;
  user-select: none;
}
.sortable:hover { background: #f0f0f0; }

.lot-info-bar {
  background: white;
  padding: 10px 16px;
  border-radius: 6px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
}

.info-grid { display: flex; flex-wrap: wrap; gap: 16px; }
.info-item { display: flex; flex-direction: column; gap: 2px; }
.label { font-size: 11px; color: #999; }
.value { font-size: 13px; color: #333; font-weight: 500; }

.options-bar {
  background: white;
  padding: 8px 16px;
  border-radius: 6px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  font-size: 12px;
}

.opt-group { display: flex; align-items: center; gap: 8px; }
.opt-label { color: #666; font-weight: 500; white-space: nowrap; }

.export-btn {
  background: #52c41a;
  color: white;
  border: none;
  border-radius: 4px;
  padding: 6px 16px;
  cursor: pointer;
  font-size: 13px;
}
.export-btn:hover {
  background: #73d13d;
}

.ink-control-group {
  background: #f9f0ff;
  border: 1px solid #d3adf7;
  border-radius: 6px;
  padding: 3px 8px;
}

.ink-rule-select {
  font-size: 12px;
  padding: 3px 8px;
  border: 1px solid #d3adf7;
  border-radius: 4px;
  background: #fff;
  color: #333;
  cursor: pointer;
}

.ink-toggle-btn {
  background: #fff;
  color: #722ed1;
  border: 1px solid #722ed1;
  border-radius: 4px;
  padding: 4px 12px;
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  transition: all 0.2s;
}
.ink-toggle-btn:hover:not(:disabled) {
  background: #efdbff;
}
.ink-toggle-btn.active {
  background: #722ed1;
  color: #fff;
  box-shadow: 0 1px 4px rgba(114, 46, 209, 0.35);
}
.ink-toggle-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.bin-table .ink-fail-row {
  background: #f9f0ff;
  color: #531dab;
}
.bin-table .ink-fail-row td:first-child {
  background: #f9f0ff;
  color: #531dab;
}
.ink-bin-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 5px;
  font-size: 10px;
  border-radius: 3px;
  background: #efdbff;
  color: #722ed1;
  font-weight: 600;
}
.ink-site-empty {
  color: #bfbfbf;
}
.ink-fail-value {
  color: #722ed1;
  font-weight: 600;
}
.ink-fail-comment {
  text-align: left !important;
  font-size: 11px;
  color: #722ed1;
  font-weight: 400;
}

.map-section-header {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.map-ink-badge {
  font-size: 11px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 10px;
  background: #f5f5f5;
  color: #666;
  border: 1px solid #d9d9d9;
}
.map-ink-badge.active {
  background: #f9f0ff;
  color: #722ed1;
  border-color: #d3adf7;
}
.ink-legend-item {
  border-bottom: 1px dashed #e8d5f7;
  padding-bottom: 4px;
  margin-bottom: 2px;
  color: #531dab;
  font-weight: 600;
}

.wafer-coord-panel {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 12;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}

.wafer-coord-box {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px;
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid #d9d9d9;
  border-radius: 4px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
  font-size: 12px;
  color: #333;
}

.wafer-coord-box label {
  font-weight: 600;
  color: #555;
  user-select: none;
}

.wafer-coord-input {
  width: 54px;
  height: 22px;
  padding: 0 4px;
  border: 1px solid #ccc;
  border-radius: 3px;
  font-size: 12px;
  outline: none;
}

.wafer-coord-input:focus {
  border-color: #1890ff;
}

.wafer-coord-btn {
  height: 22px;
  padding: 0 8px;
  border: 1px solid #1890ff;
  border-radius: 3px;
  background: #1890ff;
  color: #fff;
  font-size: 12px;
  cursor: pointer;
  line-height: 20px;
}

.wafer-coord-btn:hover {
  background: #40a9ff;
  border-color: #40a9ff;
}

.wafer-coord-error {
  padding: 4px 8px;
  background: #fff2f0;
  border: 1px solid #ffccc7;
  border-radius: 4px;
  color: #cf1322;
  font-size: 12px;
  font-weight: 500;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.bin-table-area {
  background: white;
  border-radius: 6px;
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  overflow-x: auto;
  width: 100%; /* 关键：容器宽度根据表格内容自适应 */
  max-width: 100%;    /* 关键：防止超出屏幕 */
}

.bin-table { 
  /* width: 100%;  */
  border-collapse: collapse; 
  font-size: 12px; 
  table-layout: auto; /* 关键：让浏览器根据内容自动计算列宽 */
}
.bin-table th, .bin-table td {
border: 1px solid #f0f0f0;
  padding: 5px 12px; /* 增加一点左右内边距提升可读性 */
  text-align: center;
  white-space: nowrap; /* 保持文字不换行 */
  min-width: 60px;     /* 关键：设置最小宽度防止太挤 */
}
.bin-table th { background: #fafafa; color: #666; }
.pass-row { background: #f6ffed; }
.summary-row { background: #fafafa; font-weight: 500; }
.bin-link { color: #1890ff; cursor: pointer; text-decoration: underline; }

.bin-table th,
.bin-table td {
  box-sizing: border-box;
}

.bin-table th:nth-child(1),
.bin-table td:nth-child(1) {
  position: sticky;
  left: 0;
  z-index: 2;
  width: 72px;
  min-width: 72px;
  max-width: 72px;
  background: #fff;
}

.bin-table th:nth-child(2),
.bin-table td:nth-child(2) {
  position: sticky;
  left: 72px;
  z-index: 2;
  width: 160px;
  min-width: 160px;
  max-width: 160px;
  background: #fff;
  box-shadow: 2px 0 4px rgba(0, 0, 0, 0.06);
}

.bin-table th:nth-child(1),
.bin-table th:nth-child(2) {
  z-index: 4;
  background: #fafafa;
}

.bin-table .pass-row td:nth-child(1),
.bin-table .pass-row td:nth-child(2) {
  background: #f6ffed;
}

.bin-table .summary-row td:first-child {
  position: sticky;
  left: 0;
  z-index: 3;
  width: 232px;
  min-width: 232px;
  max-width: 232px;
  background: #fafafa;
  box-shadow: 2px 0 4px rgba(0, 0, 0, 0.06);
}

.bottom-area {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  background: white;
  border-radius: 6px;
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
}

.map-section { flex-shrink: 0; display: flex; flex-direction: column; gap: 8px; }
.chart-section { flex: 1; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.section-title { font-size: 13px; font-weight: 600; text-align: center; }

.map-with-legend { display: flex; gap: 8px; align-items: flex-start; }

.bin-legend {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 800px;
  overflow-y: auto;
  padding-right: 4px;
}

.bin-icon {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 4px;
  border-radius: 3px;
  cursor: pointer;
  font-size: 13px;
  white-space: nowrap;
}
.bin-icon.selected { background: #e6f7ff; }
.bin-icon:hover { background: #f5f5f5; }

.bin-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}

/* 复测分析 */
.retest-section {
  background: white;
  border-radius: 6px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  overflow: hidden;
}

.retest-header {
  display: flex;
  justify-content: space-between;
  padding: 10px 16px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  background: #fafafa;
  border-bottom: 1px solid #f0f0f0;
}
.retest-header:hover { background: #f0f0f0; }

.retest-totals {
  display: flex;
  gap: 16px;
  padding: 10px 16px;
  flex-wrap: wrap;
  font-size: 12px;
  border-bottom: 1px solid #f0f0f0;
}

.total-item { padding: 4px 10px; border-radius: 4px; background: #f5f5f5; }
.total-item.pass { background: #f6ffed; color: #52c41a; }
.total-item.fail { background: #fff2f0; color: #ff4d4f; }
.total-item.change { background: #fff7e6; color: #fa8c16; }
.total-item.warn { background: #fffbe6; color: #d46b08; border: 1px solid #ffe58f; }
.unretested-badge { cursor: pointer; user-select: none; transition: background 0.15s; }
.unretested-badge:hover { background: #fff1b8; }
.unretested-toggle { margin-left: 4px; font-size: 10px; }
.unretested-panel { background: #fffdf5; border-bottom: 1px solid #f0f0f0; }
.unretested-panel-title { color: #ad4e00; }
.row-warn { background: #fffbe6; }

.retest-tables {
  display: flex;
  gap: 16px;
  padding: 12px 16px;
}

.retest-table-wrap { flex: 1; }
.table-title { font-size: 12px; font-weight: 600; margin-bottom: 6px; color: #666; }

.retest-table { width: 100%; border-collapse: collapse; font-size: 11px; }
.retest-table th, .retest-table td {
  border: 1px solid #f0f0f0;
  padding: 4px 8px;
  text-align: center;
}
.retest-table th { background: #fafafa; }

.row-improve { background: #f6ffed; }
.row-drop { background: #fff2f0; }
.row-change { background: #fff7e6; }
.row-same { color: #999; }

.filter-tip {
  font-size: 11px;
  font-weight: normal;
  color: #1890ff;
  margin-left: 8px;
}

.clear-link {
  color: #ff4d4f;
  margin-left: 4px;
  text-decoration: underline;
  cursor: pointer;
}

.filter-row th {
  background: #fafafa;
  padding: 3px 4px !important;
}

.retest-input-filter {
  width: 100%;
  max-width: 65px;
  padding: 2px 4px;
  font-size: 11px;
  border: 1px solid #d9d9d9;
  border-radius: 3px;
  text-align: center;
  box-sizing: border-box;
  background: #fff;
}
.retest-input-filter:focus {
  outline: none;
  border-color: #40a9ff;
  box-shadow: 0 0 0 2px rgba(24, 144, 255, 0.2);
}

/* 失效数据对比 */
.fail-compare-btn {
  padding: 1px 10px;
  font-size: 11px;
  border: 1px solid #1890ff;
  border-radius: 3px;
  background: #fff;
  color: #1890ff;
  cursor: pointer;
  transition: all 0.15s;
}
.fail-compare-btn:hover { background: #e6f7ff; }
.fail-compare-btn.active {
  background: #1890ff;
  color: #fff;
}

.fail-compare-panel {
  margin: 0 16px 12px;
  padding: 10px 12px;
  background: #fafcff;
  border: 1px solid #d6e9ff;
  border-radius: 6px;
}
.fail-compare-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  color: #1c5fa8;
}
.fail-compare-close {
  border: none;
  background: transparent;
  color: #999;
  font-size: 16px;
  cursor: pointer;
  line-height: 1;
}
.fail-compare-close:hover { color: #ff4d4f; }

.fail-compare-loading { color: #999; font-size: 12px; padding: 8px 0; }

.fail-compare-runs {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fail-compare-run {
  border: 1px solid #eef2f7;
  border-radius: 4px;
  background: #fff;
  padding: 6px 8px;
}
.fail-compare-run-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  font-weight: 600;
  color: #555;
  margin-bottom: 4px;
}
.fail-compare-run-tag {
  padding: 1px 8px;
  border-radius: 3px;
  background: #e6f4ff;
  color: #0958ad;
}
.fail-compare-pass { color: #52c41a; }
.fail-compare-fail { color: #ff4d4f; }
.fail-compare-count { color: #999; font-weight: normal; }

.fail-compare-table { table-layout: fixed; }
.fail-compare-name {
  text-align: left !important;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: monospace;
}
.fail-compare-val { color: #ff4d4f; font-weight: 600; font-family: monospace; }
.fail-over { color: #ff4d4f; }
.fail-under { color: #fa8c16; }
.fail-compare-nofail {
  color: #52c41a;
  font-size: 12px;
  padding: 4px 0;
}

.status-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

.filter-detail-btn {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
  border: 1px solid #91d5ff;
  background: #e6f7ff;
  color: #1890ff;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.2s;
}
.filter-detail-btn:hover {
  background: #1890ff;
  color: #fff;
  border-color: #1890ff;
}
.filter-detail-btn.active {
  background: #1890ff;
  color: #fff;
  font-weight: 600;
  border-color: #096dd9;
}

.row-selected {
  outline: 2px solid #1890ff;
  outline-offset: -2px;
  background-color: #e6f7ff !important;
}

.mini-clear-btn {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 3px;
  border: 1px solid #d9d9d9;
  background: #f5f5f5;
  color: #666;
  cursor: pointer;
}
.mini-clear-btn:hover {
  background: #ff4d4f;
  color: white;
  border-color: #ff4d4f;
}

/* Bin详情弹窗 */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 200;
}
.modal {
  background: white;
  border-radius: 8px;
  padding: 16px;
  box-shadow: 0 4px 20px rgba(0,0,0,0.2);
}
.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  font-size: 14px;
  font-weight: 600;
}
.modal-close { cursor: pointer; color: #999; font-size: 18px; }
.modal-close:hover { color: red; }

.bin-tooltip {
  position: absolute;
  background: rgba(0,0,0,0.78);
  color: white;
  padding: 5px 10px;
  border-radius: 4px;
  font-size: 12px;
  pointer-events: none;
  white-space: nowrap;
  z-index: 100;
}

.modal-btn {
  padding: 8px 20px;
  border-radius: 5px;
  cursor: pointer;
  font-size: 13px;
  border: none;
  font-weight: 500;
  transition: all 0.2s ease;
}
.modal-btn.cancel {
  background: #f0f0f0;
  color: #555;
}
.modal-btn.cancel:hover {
  background: #e4e4e4;
}
.modal-btn.confirm {
  background: #1890ff;
  color: white;
}
.modal-btn.confirm:hover {
  background: #40a9ff;
}
.modal-btn.confirm:disabled {
  background: #bae7ff;
  color: rgba(255, 255, 255, 0.7);
  cursor: not-allowed;
}

.transfer-map-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #e6f7ff;
  border: 1px solid #91d5ff;
  border-radius: 6px;
  padding: 6px 12px;
  font-size: 13px;
  color: #0050b3;
  width: 800px;
  box-sizing: border-box;
}

.transfer-map-info {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.transfer-badge {
  background: #1890ff;
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 3px;
}

.transfer-count {
  color: #555;
  font-size: 12px;
}

.clear-transfer-btn {
  background: #fff;
  border: 1px solid #91d5ff;
  color: #1890ff;
  padding: 3px 10px;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  font-weight: 500;
  transition: all 0.2s;
  white-space: nowrap;
}

.clear-transfer-btn:hover {
  background: #1890ff;
  color: #fff;
  border-color: #1890ff;
}
</style>
