<template>
  <div class="multi-analysis-view">
    <!-- 顶部LOT信息栏 -->
    <div class="lot-info-bar">
      <div class="info-grid">
        <div class="info-item">
          <span class="label">名称</span>
          <div class="editable-name">
            <input 
              v-model="options.single_lot_name" 
              class="name-input" 
              placeholder="all_lot"
            />
          </div>
        </div>
        <div class="info-item">
          <span class="label">LOT数量</span>
          <span class="value">{{ lots.length }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试项数</span>
          <span class="value">{{ params.length }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试数量</span>
          <span class="value">{{ totalDieCount }}</span>
        </div>
        <div class="info-item">
          <span class="label">PASS数量</span>
          <span class="value">{{ totalPassCount }}</span>
        </div>
        <div class="info-item">
          <span class="label">平均良率</span>
          <span class="value" :style="yieldColor(averageYield)">
            {{ averageYield ? (averageYield * 100).toFixed(2) + '%' : '-' }}
          </span>
        </div>
        <div class="info-item-actions" style="display: flex; gap: 12px;">
          <button class="btn-export" @click="openAiAnalysis">🤖 AI分析{{ selectedParams.length ? ` (${selectedParams.length})` : '' }}</button>
          <button class="btn-export" @click="openMultiBin">📊 BIN分析</button>
          <button 
            class="btn-export" 
            :disabled="exporting" 
            @click="handleExport"
            :style="exporting ? { 
              background: `linear-gradient(to right, #52c41a ${exportProgress}%, #73d13d ${exportProgress}%)`,
              transition: 'background 0.3s'
            } : {}"
          >
            <template v-if="!exporting">📁 导出 Excel</template>
            <template v-else>导出中 {{ exportProgress }}%</template>
          </button>
          <button 
            class="btn-export save-report-btn" 
            :class="{ saved: isSavedReport }" 
            @click="handleSaveToReport"
          >
            {{ isSavedReport ? '💾 已保存到报表' : '💾 保存到报表中心' }}
          </button>
          
          <template v-if="options.mode === 'single' && options.mean_limit === 'hide'">
            <button class="btn-export" style="margin-left: 120px;" @click="triggerExportLimit">📤 导出 Limit</button>
            <button class="btn-export" @click="triggerImportLimit">📥 导入 Limit</button>
            <button class="btn-export" @click="toggleFilterEdited">
              {{ filterEditedOnly ? '🔍 显示全部' : '🔍 仅看已修改' }}
            </button>
            <button class="btn-export" style="background-color: #1890ff; color: white;" @click="handleRecalc">🧮 Calc</button>
            <span v-if="overallYieldNew !== null" style="font-size: 13px; font-weight: bold; color: #1890ff; align-self: center; margin-left: 8px; white-space: nowrap;">
              重算总良率: {{ (overallYieldNew * 100).toFixed(2) }}%
            </span>
            <input type="file" ref="limitFileInput" style="display: none" @change="onLimitFileSelected" />
          </template>
        </div>
      </div>
    </div>

    <!-- 主体：左侧Options + 右侧表格 -->
    <div class="main-body">
      <!-- 左侧Options面板 -->
      <div class="options-panel">
        <div class="options-title">Options</div>

        <div class="option-group">
          <label>Filter</label>
          <div class="radio-group">
            <label><input type="radio" v-model="options.filter_type" value="all" /> ALL_DATA</label>
            <label><input type="radio" v-model="options.filter_type" value="filter_by_limit" /> Filter by limit</label>
            <label><input type="radio" v-model="options.filter_type" value="pass" /> PASS</label>
          </div>
        </div>



        <div class="option-group">
          <label>char_mode</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.char_mode" value="lot" /> LOT</label>
            <label><input type="radio" v-model="options.char_mode" value="single" /> Single</label>
          </div>
        </div>

        <div class="option-group">
          <label>chars_row</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.chars_row" :value="1" :disabled="options.char_mode === 'lot'" /> 1</label>
            <label><input type="radio" v-model="options.chars_row" :value="3" :disabled="options.char_mode === 'lot'" /> 3</label>
            <label><input type="radio" v-model="options.chars_row" :value="5" :disabled="options.char_mode === 'lot'" /> 5</label>
          </div>
        </div>

        <div class="option-group">
          <label>Mode</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.mode" value="lot" /> LOT</label>
            <label><input type="radio" v-model="options.mode" value="single" /> Single</label>
          </div>
        </div>

        <div class="option-group" v-if="options.mode === 'lot'">
          <label>Delta LOT (%)</label>
          <input
            v-model.number="options.delta_site"
            type="number"
            step="0.1"
            min="0"
          />
        </div>

        <div class="option-group" style="margin-top: 20px;">
          <div
            class="modify-limit-toggle"
            @click="toggleModifyLimit"
          >
            <span>Modify_Limit</span>
            <span>{{ options.modify_limit_enabled ? '▲' : '▼' }}</span>
          </div>
          <template v-if="options.modify_limit_enabled">
            <div style="margin-top: 8px;">
              <label style="display: block; margin-bottom: 4px;">Implementation</label>
              <select v-model="options.modify_limit_method">
                <option value="nsigma">N-Sigma</option>
              </select>
            </div>
            <div
              v-if="options.modify_limit_method === 'nsigma'"
              style="margin-top: 8px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap;"
            >
              <span style="font-size: 12px; color: #555;">N =</span>
              <input
                v-model.number="options.modify_limit_n"
                type="number"
                min="1"
                max="20"
                step="0.5"
                style="width: 60px;"
              />
              <button class="btn-export" style="padding: 3px 12px;" @click="applyNsigmaLimits">应用</button>
              <button class="btn-export" style="width: 100%; margin-top: 16px; padding: 3px 12px; background-color: #faad14;" @click="restoreOriginalLimits">恢复原来</button>
              <span v-if="modifyLimitStatus" style="width: 100%; font-size: 12px; color: #1890ff;">{{ modifyLimitStatus }}</span>
            </div>
          </template>
        </div>
      </div>

      <!-- 右侧内容区 -->
      <div class="content-area">
        <div class="table-area" ref="tableAreaRef">
          <ag-grid-vue
            class="ag-theme-alpine"
            :rowData="gridData"
            :columnDefs="columnDefs"
            :defaultColDef="defaultColDef"
            :components="{ LotHeaderGroup }"
            rowSelection="multiple"
            :suppressRowClickSelection="true"
            style="width:100%;height:100%"
            @grid-ready="onGridReady"
            @selection-changed="onSelectionChanged"
            @cell-clicked="onCellClicked"
            @cell-mouse-down="onCellMouseDown"
            @cell-mouse-over="onCellMouseOver"
            @body-scroll="updateRangeHighlight"
            @column-header-clicked="onColumnHeaderClicked"
            @cell-value-changed="onCellValueChanged"
            :isExternalFilterPresent="isExternalFilterPresent"
            :doesExternalFilterPass="doesExternalFilterPass"
          />
          <div v-if="copyToast" class="copy-toast">{{ copyToast }}</div>
        </div>
        <div v-if="loading && !gridData.length" class="loading-overlay">加载中...</div>
      </div>
    </div>

    <div v-if="renameDialog.visible" class="rename-dialog-mask" @click.self="closeRenameDialog">
      <div class="rename-dialog">
        <div class="rename-title">修改 LOT 名称</div>
        <input
          v-model="renameDialog.name"
          class="rename-input"
          @keydown.enter="confirmRenameDialog"
          @keydown.esc="closeRenameDialog"
        />
        <div class="rename-actions">
          <button class="rename-btn secondary" @click="closeRenameDialog">取消</button>
          <button class="rename-btn primary" @click="confirmRenameDialog">确认</button>
        </div>
      </div>
    </div>

    <AiDataAnalysisPanel
      ref="aiPanelRef"
      :targetKey="aiTargetKey"
      modeType="multi"
      :lots="lots"
      :lotDetails="lotDetails"
      :testItems="gridData"
      :selectedParams="selectedParams"
      :options="options"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick, defineComponent, h } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AgGridVue } from 'ag-grid-vue3'
import ExcelJS from 'exceljs'
import { saveAs } from 'file-saver'
import api from '@/api'
import AiDataAnalysisPanel from '@/components/AiDataAnalysisPanel.vue'

const route = useRoute()
const router = useRouter()
const lotIdsStr = route.query.lot_ids as string

const selectedParams = ref<any[]>([])
const aiPanelRef = ref<any>(null)
const aiTargetKey = computed(() => {
  const ids = lots.value && lots.value.length ? lots.value.map((l: any) => l.id).join('_') : (lotIdsStr || '').replace(/,/g, '_')
  return `multi_${ids || 'default'}`
})

function onSelectionChanged() {
  if (!gridApi.value) return
  selectedParams.value = gridApi.value.getSelectedRows
    ? gridApi.value.getSelectedRows()
    : gridApi.value.getSelectedNodes().map((n: any) => n.data)
}

function openAiAnalysis() {
  aiPanelRef.value?.openOrTriggerAnalysis()
}

const openMultiBin = () => {
  const currentLotIds = lots.value && lots.value.length ? lots.value.map(l => l.id).join(',') : lotIdsStr
  const url = router.resolve(`/multi-bin?lot_ids=${currentLotIds}`).href
  window.open(url, '_blank')
}

const lots = ref<any[]>([])
const params = ref<any[]>([])
const lotDetails = ref<any[]>([])
const loading = ref(true)
const gridApi = ref<any>(null)
const lotDisplayNames = ref<Record<string, string>>({})
const renameDialog = ref({
  visible: false,
  lotId: '',
  name: '',
})

const options = ref({
  filter_type: 'all',
  sigma: 3,
  char_mode: 'lot',
  chars_row: 3,
  single_lot_name: 'all_lot',
  mode: 'lot',
  delta_site: 3,
  mean_limit: 'show',
  modify_limit_enabled: false,
  modify_limit_method: 'nsigma',
  modify_limit_n: 6,
})

const modifyLimitStatus = ref('')
// Remember the mode / mean-limit choice from before Modify_Limit was opened,
// so closing it restores the default statistics table the user had.
let preModifyMode: string | null = null
let preModifyMeanLimit: string | null = null

function toggleModifyLimit() {
  options.value.modify_limit_enabled = !options.value.modify_limit_enabled
  handleModifyLimitToggle()
}

function handleModifyLimitToggle() {
  if (options.value.modify_limit_enabled) {
    if (preModifyMode === null) {
      preModifyMode = options.value.mode
      preModifyMeanLimit = options.value.mean_limit
    }
    // Clicking Modify_Limit switches to Single view with Mean_limit hidden
    // so that the LL_new / UL_new columns become available.
    options.value.mode = 'single'
    options.value.mean_limit = 'hide'
  } else if (preModifyMode !== null) {
    // Closing Modify_Limit hides the new-limit columns and restores the
    // default statistics table that was shown before.
    options.value.mode = preModifyMode
    options.value.mean_limit = preModifyMeanLimit || 'show'
    preModifyMode = null
    preModifyMeanLimit = null
  } else {
    options.value.mean_limit = 'show'
  }
  modifyLimitStatus.value = ''
}

const exporting = ref(false)
const exportProgress = ref(0)
const LOT_COLORS = ['#4dabf7', '#ff6b6b', '#69db7c', '#ffd43b', '#e599f7', '#ffa94d', '#74c0fc', '#a9e34b']

function fmtNum(val: any) {
  return val === null || val === undefined || Number.isNaN(Number(val)) ? '-' : Number(val).toFixed(4)
}

function defaultLotDisplayName(lot: any) {
  if (lot?.lot_id && lot?.wafer_id) return `${lot.lot_id}-${lot.wafer_id}`
  return lot?.wafer_id || lot?.lot_id || lot?.filename || `LOT ${lot?.id ?? ''}`
}

function getLotDisplayName(lot: any) {
  return lotDisplayNames.value[String(lot.id)] || defaultLotDisplayName(lot)
}

function ensureLotDisplayNames() {
  lots.value.forEach((lot: any) => {
    const key = String(lot.id)
    if (!lotDisplayNames.value[key]) {
      lotDisplayNames.value[key] = defaultLotDisplayName(lot)
    }
  })
}

function openRenameDialog(lot: any) {
  renameDialog.value = {
    visible: true,
    lotId: String(lot.id),
    name: getLotDisplayName(lot),
  }
}

function confirmRenameDialog() {
  const lotId = renameDialog.value.lotId
  if (!lotId) return
  const trimmed = renameDialog.value.name.trim()
  if (!trimmed) return
  lotDisplayNames.value = {
    ...lotDisplayNames.value,
    [lotId]: trimmed,
  }
  closeRenameDialog()
  gridApi.value?.refreshHeader?.()
}

function closeRenameDialog() {
  renameDialog.value = {
    visible: false,
    lotId: '',
    name: '',
  }
}

function openRenameDialogById(lotId: string) {
  const lot = lots.value.find((item: any) => String(item.id) === lotId)
  if (lot) openRenameDialog(lot)
}

const LotHeaderGroup = defineComponent({
  props: {
    params: { type: Object, required: true },
  },
  setup(props) {
    return () => h(
      'span',
      {
        class: 'lot-header-label',
        title: 'Double click to rename',
        onDblclick: (event: MouseEvent) => {
          event.preventDefault()
          event.stopPropagation()
          const params = props.params as any
          params.openRename?.(params.lotId)
        },
      },
      (props.params as any).displayName
    )
  },
})

function getLotMeans(row: any) {
  return lots.value
    .map(lot => row.lots?.[String(lot.id)]?.mean)
    .filter((val: any) => val !== null && val !== undefined && !Number.isNaN(Number(val)))
    .map((val: any) => Number(val))
}

// 转换数据为 ag-grid 格式 (合并后的统计数据)
const gridData = computed(() => {
  return params.value.map(p => ({
    item_number: p.item_number,
    item_name: p.item_name,
    unit: p.unit,
    lower_limit: p.lower_limit,
    upper_limit: p.upper_limit,
    comment: p.comment || '',
    lots: p.lots || {},
    ll_new: p.ll_new ?? null,
    ul_new: p.ul_new ?? null,
    fail_new: p.fail_new ?? null,
    yield_new: p.yield_new ?? null,
    ...(p.overall_stats || {})
  }))
})

const totalDieCount = computed(() => {
  if (options.value.filter_type === 'pass') {
    return totalPassCount.value
  }
  if (lotDetails.value.length) {
    return lotDetails.value.reduce((sum, lot) => sum + (lot.die_count || 0), 0)
  }
  return 0
})

const totalPassCount = computed(() => {
  if (lotDetails.value.length) {
    return lotDetails.value.reduce((sum, lot) => sum + (lot.pass_count || 0), 0)
  }
  return 0
})

const averageYield = computed(() => {
  if (options.value.filter_type === 'pass') {
    return totalPassCount.value > 0 ? 1.0 : 0
  }
  if (lotDetails.value.length) {
    const totalPass = totalPassCount.value
    const totalDie = totalDieCount.value
    return totalDie > 0 ? totalPass / totalDie : 0
  }
  return 0
})

const defaultColDef = {
  resizable: true,
  sortable: true,
  filter: true,
  floatingFilter: true,
  minWidth: 80,
  cellClassRules: {
    'cell-range-selected': (params: any) => isCellInSelectedRange(params.node?.rowIndex, params.column?.getColId?.())
  }
}

const floatingFilterCol = {
  filter: true,
  floatingFilter: true,
  suppressMenu: false,
  suppressHeaderMenuButton: false,
  suppressHeaderFilterButton: false,
  floatingFilterComponentParams: { suppressFilterButton: true },
}

const columnDefs = computed(() => {
  const baseDefs: any[] = [
    { 
      headerName: '#', 
      field: 'item_number', 
      width: 90, 
      pinned: 'left',
      checkboxSelection: true,
      headerCheckboxSelection: true,
      filter: true,
      floatingFilter: true,
      suppressMenu: false,
      suppressHeaderMenuButton: false,
      suppressHeaderFilterButton: false,
      floatingFilterComponentParams: { suppressFilterButton: true }
    },
    {
      headerName: 'TestItem',
      field: 'item_name',
      width: 200,
      pinned: 'left',
      cellStyle: { color: '#1890ff', cursor: 'pointer' },
      filter: true,
      floatingFilter: true,
      suppressMenu: false,
      suppressHeaderMenuButton: false,
      suppressHeaderFilterButton: false,
      floatingFilterComponentParams: { suppressFilterButton: true }
    },
    { headerName: 'L.Limit', field: 'lower_limit', width: 100, ...floatingFilterCol },
    { headerName: 'U.Limit', field: 'upper_limit', width: 100, ...floatingFilterCol },
    { headerName: 'Units', field: 'unit', width: 80, ...floatingFilterCol },
    { headerName: 'Min', field: 'min_val', width: 100, valueFormatter: (p: any) => fmtNum(p.value), ...floatingFilterCol },
    { headerName: 'Max', field: 'max_val', width: 100, valueFormatter: (p: any) => fmtNum(p.value), ...floatingFilterCol },
    { headerName: 'Exec Qty', field: 'exec_qty', width: 90 },
    {
      headerName: 'Failures',
      field: 'fail_count',
      width: 90,
      filter: 'agNumberColumnFilter',
      filterParams: { defaultOption: 'greaterThan' },
    },
    {
      headerName: 'Fail Rate',
      field: 'fail_rate',
      width: 90,
      valueFormatter: (p: any) => {
        const val = p.data.fail_count / p.data.exec_qty
        return isNaN(val) ? '0%' : (val * 100).toFixed(3) + '%'
      }
    },
    {
      headerName: 'Yield',
      field: 'yield_rate',
      width: 90,
      valueFormatter: (p: any) => p.value ? (p.value * 100).toFixed(2) + '%' : '-'
    },
  ]

  if (options.value.mode === 'lot') {
    baseDefs.push(
      ...lots.value.map((lot, idx) => ({
        headerName: getLotDisplayName(lot),
        groupId: `lot_${lot.id}`,
        headerGroupComponent: LotHeaderGroup,
        headerGroupComponentParams: {
          lotId: String(lot.id),
          openRename: openRenameDialogById,
        },
        marryChildren: true,
        headerClass: 'lot-stat-header',
        children: [
          {
            headerName: 'Mean',
            colId: `lot_${lot.id}_mean`,
            width: 100,
            valueGetter: (p: any) => p.data.lots?.[String(lot.id)]?.mean,
            valueFormatter: (p: any) => fmtNum(p.value),
            cellStyle: { color: LOT_COLORS[idx % LOT_COLORS.length], fontWeight: 600 }
          },
          {
            headerName: 'Stdev',
            colId: `lot_${lot.id}_stdev`,
            width: 100,
            valueGetter: (p: any) => p.data.lots?.[String(lot.id)]?.stdev,
            valueFormatter: (p: any) => fmtNum(p.value),
            cellStyle: { color: LOT_COLORS[idx % LOT_COLORS.length], fontWeight: 600 }
          },
        ]
      }))
    )
    baseDefs.push(
      {
        headerName: 'Mean Delta',
        field: 'mean_delta',
        width: 120,
        valueGetter: (p: any) => {
          const values = getLotMeans(p.data)
          if (values.length < 2) return null
          return Math.max(...values) - Math.min(...values)
        },
        valueFormatter: (p: any) => fmtNum(p.value),
        cellStyle: (p: any) => {
          const delta = p.value
          const allLotMean = p.data.mean
          const threshold = Math.abs((allLotMean || 0) * (options.value.delta_site / 100))
          if (delta !== null && delta !== undefined && allLotMean !== null && allLotMean !== undefined && delta > threshold) {
            return { color: 'red', fontWeight: 'bold' }
          }
          return {}
        }
      },
      {
        headerName: 'Mean_%',
        colId: 'mean_pct',
        width: 100,
        valueGetter: (p: any) => {
          const values = getLotMeans(p.data)
          if (values.length < 2 || p.data.mean === null || p.data.mean === undefined) return null
          if (Math.abs(p.data.mean) < 0.05) return 0
          return (Math.max(...values) - Math.min(...values)) / p.data.mean
        },
        valueFormatter: (p: any) => p.value !== null && p.value !== undefined ? (p.value * 100).toFixed(2) + '%' : '-',
      },
    )
  } else {
    if (options.value.mean_limit === 'show') {
      baseDefs.push(
        { headerName: 'Mean', field: 'mean', width: 100, valueFormatter: (p: any) => fmtNum(p.value) },
        { headerName: 'Stdev', field: 'stdev', width: 100, valueFormatter: (p: any) => fmtNum(p.value) },
      )
    } else {
      // Single + Hide: show Mean / Stdev / CPK before the new-limit columns.
      baseDefs.push(
        { headerName: 'Mean', field: 'mean', width: 100, valueFormatter: (p: any) => fmtNum(p.value) },
        { headerName: 'Stdev', field: 'stdev', width: 100, valueFormatter: (p: any) => fmtNum(p.value) },
        {
          headerName: 'CPK',
          field: 'cpk',
          width: 90,
          valueFormatter: (p: any) => fmtNum(p.value),
          cellStyle: (p: any) => {
            if (p.value === null || p.value === undefined) return {}
            if (p.value < 1.0) return { color: 'red', fontWeight: 'bold' }
            if (p.value < 1.33) return { color: 'orange' }
            return {}
          }
        },
        {
          headerName: 'LL_new',
          field: 'll_new',
          width: 110,
          editable: true,
          cellClass: 'editable-cell',
          cellClassRules: {
            'limit-original-cell': (p: any) => isOriginalLimitRow(p.data),
            'limit-wider-cell': (p: any) => getLimitCompareState(p.data, 'll') === 1,
            'limit-tighter-cell': (p: any) => getLimitCompareState(p.data, 'll') === -1,
          },
          valueParser: (p: any) => p.newValue !== '' && p.newValue !== null ? Number(p.newValue) : null,
        },
        {
          headerName: 'UL_new',
          field: 'ul_new',
          width: 110,
          editable: true,
          cellClass: 'editable-cell',
          cellClassRules: {
            'limit-original-cell': (p: any) => isOriginalLimitRow(p.data),
            'limit-wider-cell': (p: any) => getLimitCompareState(p.data, 'ul') === 1,
            'limit-tighter-cell': (p: any) => getLimitCompareState(p.data, 'ul') === -1,
          },
          valueParser: (p: any) => p.newValue !== '' && p.newValue !== null ? Number(p.newValue) : null,
        },
        {
          headerName: 'cpk_new',
          field: 'cpk_new',
          width: 90,
          valueGetter: (p: any) => computeNewCpk(p.data),
          valueFormatter: (p: any) => fmtNum(p.value),
          cellStyle: (p: any) => {
            if (p.value === null || p.value === undefined) return {}
            if (p.value < 1.0) return { color: 'red', fontWeight: 'bold' }
            if (p.value < 1.33) return { color: 'orange' }
            return {}
          },
          comparator: sortWithZeroAndBlankLast,
        },
        {
          headerName: 'fail_new',
          field: 'fail_new',
          width: 100,
          filter: 'agNumberColumnFilter',
          filterParams: { defaultOption: 'greaterThan' },
          comparator: sortWithZeroAndBlankLast,
          valueFormatter: (p: any) => p.value !== null && p.value !== undefined ? p.value : '-',
        },
        {
          headerName: 'delta',
          field: 'delta',
          width: 100,
          comparator: sortWithZeroAndBlankLast,
          valueGetter: (p: any) => {
            const origFail = p.data?.fail_count
            const newFail = p.data?.fail_new
            if (origFail === null || origFail === undefined || origFail === '' ||
                newFail === null || newFail === undefined || newFail === '') return null
            const delta = Number(origFail) - Number(newFail)
            return Number.isFinite(delta) ? delta : null
          },
          valueFormatter: (p: any) => p.value !== null && p.value !== undefined ? p.value : '-',
          cellStyle: (p: any) => p.value !== null && p.value !== undefined && Number(p.value) < 0 ? { color: '#f5222d', fontWeight: 'bold' } : undefined,
        },
        {
          headerName: 'yield_new',
          field: 'yield_new',
          width: 100,
          comparator: sortWithZeroAndBlankLast,
          valueFormatter: (p: any) => p.value !== null && p.value !== undefined ? (p.value * 100).toFixed(2) + '%' : '-',
        }
      );
    }
  }

  // Single + Hide already placed CPK before the new-limit columns.
  if (!(options.value.mode === 'single' && options.value.mean_limit === 'hide')) {
    baseDefs.push({
      headerName: 'CPK',
      field: 'cpk',
      width: 90,
      valueFormatter: (p: any) => fmtNum(p.value),
      cellStyle: (p: any) => {
        if (p.value === null || p.value === undefined) return {}
        if (p.value < 1.0) return { color: 'red', fontWeight: 'bold' }
        if (p.value < 1.33) return { color: 'orange' }
        return {}
      }
    })
  }

  // Rightmost Comment column (default width: 200px, editable)
  baseDefs.push({
    headerName: 'Comment',
    field: 'comment',
    width: 200,
    editable: true,
    cellClass: 'editable-cell',
    ...floatingFilterCol
  })

  return baseDefs
})

function onGridReady(params: any) {
  gridApi.value = params.api
}

async function fetchData() {
  loading.value = true
  try {
    const data: any = await api.get('/analysis/multi/items', {
      params: { 
        lot_ids: lotIdsStr,
        filter_type: options.value.filter_type,
        sigma: options.value.sigma,
        data_range: 'final'
      }
    })
    lots.value = data.lots || []
    ensureLotDisplayNames()
    
    const itemsData = data.params || []
    
    // Load saved custom limits
    try {
      const savedLimits: any[] = await api.get(`/analysis/multi_lot/custom_limits`, {
        params: { lot_ids: lotIdsStr }
      })
      if (savedLimits && savedLimits.length > 0) {
        savedLimits.forEach((lim: any) => {
          const matched = itemsData.find((item: any) => item.item_name === lim.item_name)
          if (matched) {
            matched.ll_new = lim.ll_new
            matched.ul_new = lim.ul_new
          }
        })
      }
    } catch (e) {
      console.error('Failed to fetch custom limits:', e)
    }

    // Load report snapshot comments if opened from report center
    if (route.query.report_id) {
      try {
        const report: any = await api.get(`/reports/${route.query.report_id}`)
        if (report) {
          currentReportConfig.value = report.config_data || {}
          const reportComments = report.config_data?.comments || {}
          itemsData.forEach((item: any) => {
            if (reportComments[item.item_name] !== undefined) {
              item.comment = reportComments[item.item_name]
            }
          })
          if (report.config_data?.lot_display_names) {
            lotDisplayNames.value = { ...lotDisplayNames.value, ...report.config_data.lot_display_names }
          }
          if (!report.product_name && resolvedProductName.value) {
            try {
              await api.put(`/reports/${route.query.report_id}`, {
                product_name: resolvedProductName.value
              })
            } catch (e) {}
          }
        }
      } catch (e) {
        console.error('Failed to fetch report detail:', e)
      }
    }

    params.value = [...itemsData]

    // Auto-calculate yield if custom limits are loaded
    const hasCustom = itemsData.some((row: any) => (row.ll_new !== null && row.ll_new !== undefined && row.ll_new !== '') || (row.ul_new !== null && row.ul_new !== undefined && row.ul_new !== ''))
    if (hasCustom) {
      nextTick(() => {
        handleRecalc()
      })
    }

    // 首次加载或LOT变化时获取LOT详细信息用于汇总
    if (!lotDetails.value.length && lots.value.length) {
      const details = await Promise.all(
        lots.value.map(l => api.get(`/analysis/lot/${l.id}/info`))
      )
      lotDetails.value = details
    }
  } catch (err: any) {
    console.error('Fetch failed:', err)
    alert('获取数据失败: ' + (err.response?.data?.detail || err.message))
  } finally {
    loading.value = false
  }
}

const isSavedReport = computed(() => !!route.query.report_id)
const currentReportConfig = ref<any>({})

const resolvedProductName = computed(() => {
  const prods = (lots.value || [])
    .map(l => (l.product_name || '').trim())
    .filter(Boolean)
  if (!prods.length) return ''
  const unique = Array.from(new Set(prods))
  return unique.length === 1 ? unique[0] : unique.join(', ')
})

let autoSaveReportTimeout: any = null

async function saveReportImmediately() {
  const reportId = route.query.report_id
  if (!reportId) return

  if (autoSaveReportTimeout) {
    clearTimeout(autoSaveReportTimeout)
    autoSaveReportTimeout = null
  }

  const commentsMap: Record<string, string> = {}
  params.value.forEach(row => {
    if (row.comment && row.comment.trim()) {
      commentsMap[row.item_name] = row.comment.trim()
    }
  })

  const configData = {
    ...currentReportConfig.value,
    comments: commentsMap,
    options: options.value,
    lot_display_names: lotDisplayNames.value,
    lot_ids: lotIdsStr,
  }

  const commentSummary = Object.entries(commentsMap).map(([k, v]) => `${k}: ${v}`).join('\n')

  try {
    await api.put(`/reports/${reportId}`, {
      product_name: resolvedProductName.value || undefined,
      comment: commentSummary || undefined,
      config_data: configData
    })
    currentReportConfig.value = configData
    console.log('Multi analysis report auto-saved to DB')
  } catch (err: any) {
    console.error('Failed to save report comments:', err)
  }
}

async function handleSaveToReport() {
  const prod = resolvedProductName.value || 'MultiLot'
  const name = `${prod}_MultiAnalysis_${lots.value.length}Lots`

  const commentsMap: Record<string, string> = {}
  params.value.forEach(row => {
    if (row.comment && row.comment.trim()) {
      commentsMap[row.item_name] = row.comment.trim()
    }
  })

  const commentSummary = Object.entries(commentsMap).map(([k, v]) => `${k}: ${v}`).join('\n')

  const configData = {
    comments: commentsMap,
    options: options.value,
    lot_display_names: lotDisplayNames.value,
    lot_ids: lotIdsStr,
  }

  const currentUrl = new URL(window.location.href)

  try {
    const res: any = await api.post('/reports', {
      name: name,
      product_name: prod,
      url: currentUrl.toString(),
      type: 'Multi-Param Analysis',
      source: 'eng',
      comment: commentSummary || undefined,
      config_data: configData
    })

    const dbReportId = res.id
    currentUrl.searchParams.set('report_id', String(dbReportId))

    await api.put(`/reports/${dbReportId}`, {
      url: currentUrl.toString()
    })

    currentReportConfig.value = configData

    router.replace({
      query: { ...route.query, report_id: String(dbReportId) }
    })
    alert('成功保存到报表中心！')
  } catch (err: any) {
    alert(err?.response?.data?.detail || err?.message || '保存到报表中心失败')
  }
}

// 监听选项变化，自动刷新
watch(
  [
    () => options.value.filter_type,
    () => options.value.sigma
  ],
  () => {
    fetchData()
  }
)

watch(
  () => options.value.char_mode,
  (mode) => {
    if (mode === 'lot') {
      options.value.chars_row = 1
    }
  },
  { immediate: true }
)

// localStorage 持久化 key（按 lotIds 区分，避免不同页面互相干扰）
const EXPORT_STORAGE_KEY = `export_task_multi_${lotIdsStr}`

/**
 * 启动轮询。taskId 和 fileName 会先写入 localStorage，
 * 页面刷新后 onMounted 可自动恢复。
 */
function startPolling(taskId: string, fileName: string) {
  exporting.value = true

  // 持久化到 localStorage，刷新后可恢复
  localStorage.setItem(EXPORT_STORAGE_KEY, JSON.stringify({ taskId, fileName, progress: exportProgress.value }))

  const pollInterval = setInterval(async () => {
    try {
      const statusRes: any = await api.get(`/analysis/export_items/status/${taskId}`)
      const { status, progress, error } = statusRes

      if (status === 'completed') {
        clearInterval(pollInterval)
        exportProgress.value = 100
        localStorage.removeItem(EXPORT_STORAGE_KEY)

        // 下载独立 try/catch，失败时明确提示而不是静默吞掉
        try {
          const downloadRes: any = await api.get(`/analysis/export_items/download/${taskId}`, {
            responseType: 'blob'
          })

          console.log('[Export] downloadRes:', downloadRes)
          console.log('[Export] downloadRes.data:', downloadRes.data)
          console.log('[Export] content-type:', downloadRes.headers?.['content-type'])

          // api 拦截器在 responseType==='blob' 时返回完整 response 对象
          // downloadRes.data 才是真正的 Blob
          const blob: Blob = downloadRes.data instanceof Blob
            ? downloadRes.data
            : new Blob([downloadRes.data])

          // 若服务端返回 JSON 错误（被包成 Blob），content-type 会是 application/json
          const contentType = downloadRes.headers?.['content-type'] ?? ''
          if (contentType.includes('application/json')) {
            // 读取错误信息
            const text = await blob.text()
            console.error('[Export] server returned JSON error:', text)
            alert('下载失败（服务端错误）：' + text)
            exporting.value = false
            return
          }

          const url = window.URL.createObjectURL(blob)
          const link = document.createElement('a')
          link.href = url
          link.setAttribute('download', fileName)
          document.body.appendChild(link)
          link.click()
          document.body.removeChild(link)
          window.URL.revokeObjectURL(url)

          setTimeout(() => { exporting.value = false }, 1000)
        } catch (downloadErr) {
          console.error('[Export] download request failed:', downloadErr)
          alert('文件下载失败，请打开浏览器控制台查看详细错误')
          exporting.value = false
        }

      } else if (status === 'failed') {
        clearInterval(pollInterval)
        localStorage.removeItem(EXPORT_STORAGE_KEY)
        alert('导出失败: ' + error)
        exporting.value = false

      } else {
        // 更新进度，同步写 localStorage
        exportProgress.value = progress ?? exportProgress.value
        localStorage.setItem(EXPORT_STORAGE_KEY, JSON.stringify({ taskId, fileName, progress: exportProgress.value }))
      }
    } catch (pollErr) {
      // 轮询请求本身出错（网络断开等）
      console.error('[Export] poll status failed:', pollErr)
      clearInterval(pollInterval)
      exporting.value = false
    }
  }, 1000)
}

async function handleExport() {
  if (exporting.value) return

  let selectedItems = ''
  if (gridApi.value) {
    const selectedNodes = gridApi.value.getSelectedNodes()
    if (selectedNodes.length > 0) {
      selectedItems = selectedNodes.map((node: any) => node.data.item_number).join(',')
    }
  }

  exportProgress.value = 0

  try {
    const startRes: any = await api.post('/analysis/multi/export_items/start', null, {
      params: {
        lot_ids: lotIdsStr,
        filter_type: options.value.filter_type,
        sigma: options.value.sigma,
        data_range: 'final',
        chars_row: options.value.char_mode === 'lot' ? 1 : options.value.chars_row,
        char_mode: options.value.char_mode,
        selected_items: selectedItems,
        single_lot_name: options.value.single_lot_name,
        mode: options.value.mode,
        delta_site: options.value.delta_site,
        lot_display_names: JSON.stringify(lotDisplayNames.value),
      }
    })

    const taskId = startRes.task_id
    const fileName = `${options.value.single_lot_name}_Report.xlsx`
    startPolling(taskId, fileName)

  } catch (error) {
    alert('启动导出失败')
    exporting.value = false
  }
}

/** 页面加载时，检查是否有未完成的导出任务，若有则自动恢复 */
function resumeExportIfPending() {
  const raw = localStorage.getItem(EXPORT_STORAGE_KEY)
  if (!raw) return
  try {
    const { taskId, fileName, progress } = JSON.parse(raw)
    if (!taskId) return
    exportProgress.value = progress ?? 0
    startPolling(taskId, fileName)
  } catch {
    localStorage.removeItem(EXPORT_STORAGE_KEY)
  }
}

const tableAreaRef = ref<HTMLElement | null>(null)
const selectionRange = ref<{
  startRow: number
  endRow: number
  startColId: string
  endColId: string
} | null>(null)
const isSelecting = ref(false)
const hasDragged = ref(false)
let dragStartPos = { x: 0, y: 0 }
const copyToast = ref('')
let copyToastTimer: any = null

function showCopyToast(msg: string) {
  copyToast.value = msg
  if (copyToastTimer) clearTimeout(copyToastTimer)
  copyToastTimer = setTimeout(() => {
    copyToast.value = ''
  }, 1800)
}

function getDisplayedColumnOrder(): any[] {
  if (!gridApi.value || typeof gridApi.value.getAllDisplayedColumns !== 'function') return []
  return gridApi.value.getAllDisplayedColumns() || []
}

function isCellInSelectedRange(rowIndex: number | null | undefined, colId: string | null | undefined): boolean {
  if (!selectionRange.value || rowIndex === null || rowIndex === undefined || !colId) return false
  const minRow = Math.min(selectionRange.value.startRow, selectionRange.value.endRow)
  const maxRow = Math.max(selectionRange.value.startRow, selectionRange.value.endRow)
  if (rowIndex < minRow || rowIndex > maxRow) return false

  const cols = getDisplayedColumnOrder()
  if (!cols.length) return colId === selectionRange.value.startColId
  const startIdx = cols.findIndex((c: any) => c.getColId() === selectionRange.value?.startColId)
  const endIdx = cols.findIndex((c: any) => c.getColId() === selectionRange.value?.endColId)
  const targetIdx = cols.findIndex((c: any) => c.getColId() === colId)
  if (startIdx === -1 || endIdx === -1 || targetIdx === -1) return false
  const minCol = Math.min(startIdx, endIdx)
  const maxCol = Math.max(startIdx, endIdx)
  return targetIdx >= minCol && targetIdx <= maxCol
}

function updateRangeHighlight() {
  if (!tableAreaRef.value) return
  const cells = tableAreaRef.value.querySelectorAll('.ag-cell')
  cells.forEach((cellEl) => {
    const el = cellEl as HTMLElement
    const colId = el.getAttribute('col-id')
    const rowEl = el.closest('.ag-row') as HTMLElement | null
    const rowIndexAttr = rowEl?.getAttribute('row-index')
    const rowIndex = rowIndexAttr !== null && rowIndexAttr !== undefined ? Number(rowIndexAttr) : null
    if (rowIndex !== null && !Number.isNaN(rowIndex) && colId && isCellInSelectedRange(rowIndex, colId)) {
      el.classList.add('cell-range-selected')
    } else {
      el.classList.remove('cell-range-selected')
    }
  })
}

function onCellMouseDown(params: any) {
  const mouseEvent = params.event as MouseEvent | undefined
  if (!mouseEvent || mouseEvent.button !== 0) return
  const target = mouseEvent.target as HTMLElement | null
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.closest('.ag-selection-checkbox') || target.closest('.ag-checkbox'))) {
    return
  }
  const rowIndex = params.node?.rowIndex
  const colId = params.column?.getColId?.()
  if (rowIndex === null || rowIndex === undefined || !colId) return

  if (mouseEvent.shiftKey && selectionRange.value) {
    selectionRange.value.endRow = rowIndex
    selectionRange.value.endColId = colId
    isSelecting.value = true
    hasDragged.value = true
  } else {
    isSelecting.value = true
    hasDragged.value = false
    dragStartPos = { x: mouseEvent.clientX, y: mouseEvent.clientY }
    selectionRange.value = {
      startRow: rowIndex,
      endRow: rowIndex,
      startColId: colId,
      endColId: colId,
    }
  }
  updateRangeHighlight()
}

function onCellMouseOver(params: any) {
  if (!isSelecting.value || !selectionRange.value) return
  const mouseEvent = params.event as MouseEvent | undefined
  if (mouseEvent && mouseEvent.buttons !== undefined && (mouseEvent.buttons & 1) === 0) {
    isSelecting.value = false
    return
  }
  const rowIndex = params.node?.rowIndex
  const colId = params.column?.getColId?.()
  if (rowIndex === null || rowIndex === undefined || !colId) return

  if (rowIndex !== selectionRange.value.startRow || colId !== selectionRange.value.startColId) {
    hasDragged.value = true
  }
  if (rowIndex !== selectionRange.value.endRow || colId !== selectionRange.value.endColId) {
    selectionRange.value.endRow = rowIndex
    selectionRange.value.endColId = colId
    updateRangeHighlight()
  }
}

function onWindowMouseUp(e: MouseEvent) {
  if (!isSelecting.value) return
  const dist = Math.hypot(e.clientX - dragStartPos.x, e.clientY - dragStartPos.y)
  if (dist > 5) {
    hasDragged.value = true
  }
  isSelecting.value = false
  if (hasDragged.value) {
    setTimeout(() => {
      hasDragged.value = false
    }, 80)
  }
}

function getFormattedCellText(rowNode: any, column: any): string {
  if (!rowNode || !column) return ''
  const colDef = column.getColDef ? column.getColDef() : column
  const resolveColValue = (colOrKey: any): any => {
    let targetCol = colOrKey
    if (typeof colOrKey === 'string') {
      const cols = getDisplayedColumnOrder()
      targetCol = cols.find((c: any) => c.getColId() === colOrKey || c.getColDef?.()?.field === colOrKey)
    }
    const targetDef = targetCol?.getColDef ? targetCol.getColDef() : targetCol
    if (!targetDef) return rowNode.data?.[colOrKey]
    if (typeof targetDef.valueGetter === 'function') {
      return targetDef.valueGetter({
        data: rowNode.data,
        node: rowNode,
        colDef: targetDef,
        column: targetCol,
        api: gridApi.value,
        getValue: (fieldKey: string) => resolveColValue(fieldKey),
      })
    }
    if (targetDef.field) {
      return rowNode.data?.[targetDef.field]
    }
    return undefined
  }

  const rawValue = resolveColValue(column)
  if (typeof colDef.valueFormatter === 'function') {
    const formatted = colDef.valueFormatter({
      value: rawValue,
      data: rowNode.data,
      node: rowNode,
      colDef,
      column,
      api: gridApi.value,
    })
    return formatted === null || formatted === undefined ? '' : String(formatted)
  }
  return rawValue === null || rawValue === undefined ? '' : String(rawValue)
}

function copyTextToClipboard(text: string): Promise<void> {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text).catch(() => fallbackCopyText(text))
  }
  return fallbackCopyText(text)
}

function fallbackCopyText(text: string): Promise<void> {
  return new Promise((resolve, reject) => {
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.left = '-9999px'
      ta.style.top = '0'
      document.body.appendChild(ta)
      ta.focus()
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
      resolve()
    } catch (err) {
      reject(err)
    }
  })
}

function onWindowKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape' && selectionRange.value) {
    selectionRange.value = null
    updateRangeHighlight()
    return
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'c') {
    const activeEl = document.activeElement as HTMLElement | null
    if (activeEl && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA' || activeEl.isContentEditable)) {
      return
    }
    const nativeSel = window.getSelection()?.toString()
    if (nativeSel && nativeSel.trim().length > 0) {
      return
    }
    if (!selectionRange.value || !gridApi.value) return

    const cols = getDisplayedColumnOrder()
    if (!cols.length) return
    const startIdx = cols.findIndex((c: any) => c.getColId() === selectionRange.value?.startColId)
    const endIdx = cols.findIndex((c: any) => c.getColId() === selectionRange.value?.endColId)
    if (startIdx === -1 || endIdx === -1) return

    const minCol = Math.min(startIdx, endIdx)
    const maxCol = Math.max(startIdx, endIdx)
    const minRow = Math.min(selectionRange.value.startRow, selectionRange.value.endRow)
    const maxRow = Math.max(selectionRange.value.startRow, selectionRange.value.endRow)

    const lines: string[] = []
    for (let r = minRow; r <= maxRow; r++) {
      const rowNode = gridApi.value.getDisplayedRowAtIndex(r)
      if (!rowNode) continue
      const rowCells: string[] = []
      for (let c = minCol; c <= maxCol; c++) {
        rowCells.push(getFormattedCellText(rowNode, cols[c]))
      }
      lines.push(rowCells.join('\t'))
    }

    if (lines.length > 0) {
      e.preventDefault()
      const rowCount = lines.length
      const colCount = maxCol - minCol + 1
      copyTextToClipboard(lines.join('\n')).then(() => {
        showCopyToast(`已复制 ${rowCount} 行 × ${colCount} 列`)
      })
    }
  }
}

function onCellClicked(params: any) {
  if (hasDragged.value || params.event?.shiftKey) return
  if (selectionRange.value) {
    const isMultiCell =
      selectionRange.value.startRow !== selectionRange.value.endRow ||
      selectionRange.value.startColId !== selectionRange.value.endColId
    if (isMultiCell) return
  }
  if (params.colDef.field === 'item_number') {
    const target = params.event.target as HTMLElement;
    if (target && !target.closest('.ag-checkbox')) {
      params.node.setSelected(!params.node.isSelected());
    }
    return;
  }

  // 只有 TestItem 列才跳转
  if (params.colDef.field !== 'item_name') return;

  const paramName = params.data.item_name;
  if (paramName) {
    const url = router.resolve({
      path: '/multi-param',
      query: {
        lot_ids: lotIdsStr,
        param_name: paramName,
        mode: options.value.mode,
        single_lot_name: options.value.single_lot_name,
        lot_display_names: JSON.stringify(lotDisplayNames.value),
      }
    }).href
    window.open(url, '_blank')
  }
}

function onColumnHeaderClicked(params: any) {
  if (options.value.mode !== 'lot') return
  if (params.event?.detail !== 2) return
  const parentGroup = params.column?.getParent?.()
  const groupId = params.columnGroup?.getGroupId?.() || params.columnGroup?.groupId || parentGroup?.getGroupId?.() || parentGroup?.groupId
  if (!groupId || !String(groupId).startsWith('lot_')) return
  const lotId = String(groupId).replace('lot_', '')
  const lot = lots.value.find((item: any) => String(item.id) === lotId)
  if (lot) openRenameDialog(lot)
}

function yieldColor(val: number) {
  if (!val) return {}
  if (val < 0.8) return { color: 'red' }
  if (val < 0.95) return { color: 'orange' }
  return { color: 'green' }
}

const overallYieldNew = ref<number | null>(null)
const limitFileInput = ref<any>(null)

async function triggerExportLimit() {
  const headers = ['#', 'Bin', 'TestItem', 'L.Limit', 'U.Limit', 'Units', 'Min', 'Max', 'Exec Qty', 'Failures', 'Fail Rate', 'Yield', 'Mean', 'll_new', 'ul_new']
  const workbook = new ExcelJS.Workbook()
  const sheet = workbook.addWorksheet('Limit')
  const headerRow = sheet.addRow(headers)
  headerRow.font = { bold: true }

  // Cell colors mirror the on-screen LL_new / UL_new styling:
  // widened = red, tightened = green, unchanged = default black.
  const limitColor = (state: number) => {
    if (state === 1) return { argb: 'FFF5222D' }
    if (state === -1) return { argb: 'FF389E0D' }
    return { argb: 'FF000000' }
  }

  params.value.forEach(row => {
    const failRateVal = row.fail_count / row.exec_qty
    const yieldVal = row.yield_rate
    const llNew = isLimitBlank(row.ll_new) ? row.lower_limit : row.ll_new
    const ulNew = isLimitBlank(row.ul_new) ? row.upper_limit : row.ul_new

    const excelRow = sheet.addRow([
      row.item_number,
      row.first_fail_bin,
      row.item_name,
      row.lower_limit,
      row.upper_limit,
      row.unit,
      row.min_val,
      row.max_val,
      row.exec_qty,
      row.fail_count,
      isNaN(failRateVal) ? 0 : failRateVal,
      yieldVal,
      row.mean,
      llNew,
      ulNew,
    ])

    const llState = getLimitCompareState(row, 'll')
    const ulState = getLimitCompareState(row, 'ul')
    excelRow.getCell(14).font = { color: limitColor(llState), bold: llState !== 0 }
    excelRow.getCell(15).font = { color: limitColor(ulState), bold: ulState !== 0 }
  })

  const buffer = await workbook.xlsx.writeBuffer()
  const blob = new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  saveAs(blob, `Limit_Export_MultiLot_${lotIdsStr}.xlsx`)
}

function triggerImportLimit() {
  if (limitFileInput.value) {
    limitFileInput.value.click()
  }
}

async function onLimitFileSelected(event: any) {
  const file = event.target.files[0]
  if (!file) return
  event.target.value = ''

  const applyRows = (parsed: any[][]) => {
    parsed.forEach(parts => {
      if (parts.length < 15) return
      const itemName = parts[2]
      const llNewStr = parts[13]
      const ulNewStr = parts[14]

      const llNew = llNewStr !== '' ? Number(llNewStr) : null
      const ulNew = ulNewStr !== '' ? Number(ulNewStr) : null

      const row = params.value.find(item => item.item_name === itemName)
      if (row) {
        if (!isNaN(Number(llNew)) && llNewStr !== '') row.ll_new = llNew
        else if (llNewStr === '') row.ll_new = null

        if (!isNaN(Number(ulNew)) && ulNewStr !== '') row.ul_new = ulNew
        else if (ulNewStr === '') row.ul_new = null
      }
    })

    // Replace the array reference so the computed gridData rebuilds with overall_stats flattened.
    const importViewState = captureGridViewState()
    params.value = [...params.value]
    applyGridViewState(importViewState)
    if (gridApi.value) {
      gridApi.value.onFilterChanged()
    }
    saveCustomLimitsToBackend()
  }

  try {
    if (/\.xlsx$/i.test(file.name)) {
      const workbook = new ExcelJS.Workbook()
      await workbook.xlsx.load(await file.arrayBuffer() as any)
      const sheet = workbook.worksheets[0]
      const parsed: any[][] = []
      sheet.eachRow((row: any, rowNumber: number) => {
        if (rowNumber === 1) return
        const values = row.values as any[]
        parsed.push(values.slice(1).map((val: any) => val === null || val === undefined ? '' : String(val)))
      })
      applyRows(parsed)
    } else {
      applyRows(parseCSV(await file.text()))
    }
  } catch (err: any) {
    alert('导入 Limit 失败: ' + (err?.message || err))
  }
}

function parseCSV(text: string) {
  const lines = text.split(/\r?\n/)
  const result: any[] = []
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i].trim()
    if (!line) continue
    const parts: string[] = []
    let current = ''
    let inQuotes = false
    for (let char of line) {
      if (char === '"') {
        inQuotes = !inQuotes
      } else if (char === ',' && !inQuotes) {
        parts.push(current.trim())
        current = ''
      } else {
        current += char
      }
    }
    parts.push(current.trim())
    result.push(parts)
  }
  return result
}

function hasLimitValue(val: any) {
  return val !== null && val !== undefined && val !== ''
}

function buildLimitPayload() {
  return params.value
    .filter(row => hasLimitValue(row.ll_new) || hasLimitValue(row.ul_new))
    .map(row => ({
      item_name: row.item_name,
      ll_new: hasLimitValue(row.ll_new) ? Number(row.ll_new) : null,
      ul_new: hasLimitValue(row.ul_new) ? Number(row.ul_new) : null,
    }))
}

async function saveCustomLimitsToBackend(payload?: any[]) {
  const reqData = payload ?? buildLimitPayload()
  try {
    await api.post(`/analysis/multi_lot/save_custom_limits`, reqData, {
      params: { lot_ids: lotIdsStr }
    })
  } catch (e) {
    console.error('Failed to save custom limits:', e)
  }
}

// TrimCode units: register/trim code values, they do not take part in the N-sigma limit update.
const MODIFY_LIMIT_TRIM_CODE_UNITS = ['LSB', 'CODE', 'DB', 'BIT']

function roundTo4(val: number) {
  return Number(val.toFixed(4))
}

function isLimitBlank(val: any) {
  return val === null || val === undefined || val === ''
}

// Sorting helper: zero and blank values always sink to the bottom, regardless
// of ascending / descending order.
function sortWithZeroAndBlankLast(valueA: any, valueB: any, _nodeA: any, _nodeB: any, isDescending: boolean) {
  const aEmpty = valueA === null || valueA === undefined || valueA === '' || Number(valueA) === 0
  const bEmpty = valueB === null || valueB === undefined || valueB === '' || Number(valueB) === 0
  if (aEmpty && bEmpty) return 0
  if (aEmpty) return isDescending ? -1 : 1
  if (bEmpty) return isDescending ? 1 : -1
  return Number(valueA) - Number(valueB)
}

// True when the new limits were copied from the existing specification limits
// (TrimCode units or zero stdev) rather than computed from N-sigma.
function isOriginalLimitRow(row: any) {
  if (!row) return false
  if (isLimitBlank(row.ll_new) && isLimitBlank(row.ul_new)) return false
  const sameValue = (a: any, b: any) => {
    if (isLimitBlank(a) && isLimitBlank(b)) return true
    if (isLimitBlank(a) || isLimitBlank(b)) return false
    return Number(a) === Number(b)
  }
  return sameValue(row.ll_new, row.lower_limit) && sameValue(row.ul_new, row.upper_limit)
}

// Compare a new limit with the original specification limit.
// Returns 1 when widened, -1 when tightened, 0 when equal or not comparable.
function getLimitCompareState(row: any, side: 'll' | 'ul') {
  if (!row) return 0
  const newVal = side === 'll' ? row.ll_new : row.ul_new
  const oldVal = side === 'll' ? row.lower_limit : row.upper_limit
  if (isLimitBlank(newVal) || isLimitBlank(oldVal)) return 0
  const nv = Number(newVal)
  const ov = Number(oldVal)
  if (!Number.isFinite(nv) || !Number.isFinite(ov) || nv === ov) return 0
  if (side === 'll') return nv < ov ? 1 : -1
  return nv > ov ? 1 : -1
}

// CPK calculated from the new limits (LL_new / UL_new), falling back to the
// original specification limit when that side has not been modified.
function computeNewCpk(row: any) {
  if (!row) return null
  // Only show a new CPK once at least one new limit has been set.
  if (isLimitBlank(row.ll_new) && isLimitBlank(row.ul_new)) return null
  const stats = row.overall_stats || {}
  const rawMean = stats.mean !== undefined ? stats.mean : row.mean
  const rawStdev = stats.stdev !== undefined ? stats.stdev : row.stdev
  const mean = rawMean === null || rawMean === undefined || rawMean === '' ? NaN : Number(rawMean)
  const stdev = rawStdev === null || rawStdev === undefined || rawStdev === '' ? NaN : Number(rawStdev)
  if (!Number.isFinite(mean) || !Number.isFinite(stdev) || stdev <= 0) return null

  const rawLl = isLimitBlank(row.ll_new) ? row.lower_limit : row.ll_new
  const rawUl = isLimitBlank(row.ul_new) ? row.upper_limit : row.ul_new
  const ll = rawLl === null || rawLl === undefined || rawLl === '' ? NaN : Number(rawLl)
  const ul = rawUl === null || rawUl === undefined || rawUl === '' ? NaN : Number(rawUl)
  if (!Number.isFinite(ll) && !Number.isFinite(ul)) return null

  const cpu = Number.isFinite(ul) ? (ul - mean) / (3 * stdev) : Infinity
  const cpl = Number.isFinite(ll) ? (mean - ll) / (3 * stdev) : Infinity
  const cpk = Math.min(cpu, cpl)
  return Number.isFinite(cpk) ? cpk : null
}

function computeNsigmaLimitPair(mean: number, stdev: number, n: number, unit: string) {
  let ll = roundTo4(mean - n * stdev)
  let ul = roundTo4(mean + n * stdev)
  const normalizedUnit = String(unit || '').trim().toUpperCase()

  if (normalizedUnit === 'UA') {
    // Resolution is 0.1uA: anything within +/-0.1uA snaps to the +/-0.1uA boundary.
    if (Math.abs(ll) < 0.1) ll = -0.1
    if (Math.abs(ul) < 0.1) ul = 0.1
  }

  return { ll, ul }
}

async function applyNsigmaLimits() {
  const n = Number(options.value.modify_limit_n)
  if (!Number.isFinite(n) || n <= 0) {
    alert('请输入有效的 N 值')
    return
  }

  const selectedRows = gridApi.value?.getSelectedRows ? gridApi.value.getSelectedRows() : []
  if (!Array.isArray(selectedRows) || selectedRows.length === 0) {
    alert('选择了 0 个参数，请先勾选需要应用的参数')
    return
  }
  const selectedNames = new Set(selectedRows.map((row: any) => row.item_name))
  const targetRows = params.value.filter((row: any) => selectedNames.has(row.item_name))

  const toNullableNumber = (val: any) => {
    return val !== null && val !== undefined && val !== '' ? Number(val) : null
  }

  let appliedCount = 0
  let keptOriginCount = 0
  let excludedCount = 0
  let trimCodeCount = 0
  let osCount = 0
  targetRows.forEach((row: any) => {
    // Items whose name ends with / contains ACCO_DPAT never take part in the
    // N-sigma modification: their new limit / recalculated result stays empty.
    if (String(row.item_name || '').toUpperCase().includes('ACCO_DPAT')) {
      row.ll_new = null
      row.ul_new = null
      row.fail_new = null
      row.yield_new = null
      excludedCount += 1
      return
    }

    // OS parameters (name starts with OS_ or ends with _OS) use mean +/- 0.1V.
    const rowName = String(row.item_name || '').toUpperCase()
    if (rowName.startsWith('OS_') || rowName.endsWith('_OS')) {
      const osStats = row.overall_stats || {}
      const osMeanRaw = osStats.mean !== undefined ? osStats.mean : row.mean
      const osMean = osMeanRaw === null || osMeanRaw === undefined || osMeanRaw === '' ? NaN : Number(osMeanRaw)
      if (Number.isFinite(osMean)) {
        row.ll_new = roundTo4(osMean - 0.1)
        row.ul_new = roundTo4(osMean + 0.1)
        osCount += 1
      } else {
        row.ll_new = toNullableNumber(row.lower_limit)
        row.ul_new = toNullableNumber(row.upper_limit)
        keptOriginCount += 1
      }
      return
    }

    // TrimCode units copy the original specification limits instead of computing new ones.
    const normalizedUnit = String(row.unit || '').trim().toUpperCase()
    if (MODIFY_LIMIT_TRIM_CODE_UNITS.includes(normalizedUnit)) {
      row.ll_new = toNullableNumber(row.lower_limit)
      row.ul_new = toNullableNumber(row.upper_limit)
      trimCodeCount += 1
      return
    }

    const stats = row.overall_stats || {}
    const rawMean = stats.mean !== undefined ? stats.mean : row.mean
    const rawStdev = stats.stdev !== undefined ? stats.stdev : row.stdev
    const mean = rawMean === null || rawMean === undefined || rawMean === '' ? NaN : Number(rawMean)
    const stdev = rawStdev === null || rawStdev === undefined || rawStdev === '' ? NaN : Number(rawStdev)

    // Zero (or unavailable) standard deviation cannot produce a sensible N-sigma limit,
    // so fall back to the original specification limits for that item.
    if (!Number.isFinite(mean) || !Number.isFinite(stdev) || stdev === 0) {
      row.ll_new = toNullableNumber(row.lower_limit)
      row.ul_new = toNullableNumber(row.upper_limit)
      keptOriginCount += 1
      return
    }

    const { ll, ul } = computeNsigmaLimitPair(mean, stdev, n, row.unit)
    row.ll_new = ll
    row.ul_new = ul
    appliedCount += 1
  })

  const viewState = captureGridViewState()
  await handleRecalc(viewState)
  if (gridApi.value && typeof gridApi.value.onFilterChanged === 'function') {
    gridApi.value.onFilterChanged()
  }

  modifyLimitStatus.value = `已应用 N=${n}σ：${appliedCount} 行`
    + (keptOriginCount > 0 ? `，保留原 Limit ${keptOriginCount} 行（标准差为 0 或无均值）` : '')
    + (excludedCount > 0 ? `，跳过 ACCO_DPAT ${excludedCount} 行` : '')
    + (trimCodeCount > 0 ? `，沿用原 Limit（TrimCode 单位）${trimCodeCount} 行` : '')
    + (osCount > 0 ? `，OS 参数 mean±0.1V ${osCount} 行` : '')
}

async function restoreOriginalLimits() {
  const selectedRows = gridApi.value && typeof gridApi.value.getSelectedRows === 'function'
    ? gridApi.value.getSelectedRows()
    : []
  const selectedNames = new Set((selectedRows || []).map((row: any) => row.item_name))
  // Restore only works on selected rows; no selection is a no-op.
  if (selectedNames.size === 0) return
  const targetRows = params.value.filter((row: any) => selectedNames.has(row.item_name))

  let restoredCount = 0
  targetRows.forEach((row: any) => {
    // Clear modified limits entirely so these items go back to their original
    // state, do not take part in the custom-limit calculation, and disappear
    // from the "edited only" filter.
    row.ll_new = null
    row.ul_new = null
    row.fail_new = null
    row.yield_new = null
    restoredCount += 1
  })

  const viewState = captureGridViewState()
  await handleRecalc(viewState)
  if (gridApi.value && typeof gridApi.value.onFilterChanged === 'function') {
    gridApi.value.onFilterChanged()
  }
  modifyLimitStatus.value = `已恢复原状态：${restoredCount} 行`
}

const filterEditedOnly = ref(false)

const isExternalFilterPresent = () => {
  return filterEditedOnly.value
}

const doesExternalFilterPass = (node: any) => {
  const row = node.data
  return (row.ll_new !== null && row.ll_new !== undefined && row.ll_new !== '') || 
         (row.ul_new !== null && row.ul_new !== undefined && row.ul_new !== '')
}

function toggleFilterEdited() {
  filterEditedOnly.value = !filterEditedOnly.value
  if (gridApi.value) {
    gridApi.value.onFilterChanged()
  }
}

function onCellValueChanged(event: any) {
  const colId = event.column.getColId()
  if (colId === 'll_new' || colId === 'ul_new') {
    const item = params.value.find(p => p.item_name === event.data.item_name)
    if (item) {
      item[colId] = event.newValue
    }
    saveCustomLimitsToBackend()
    if (gridApi.value) {
      if (typeof gridApi.value.refreshCells === 'function') {
        gridApi.value.refreshCells({ columns: ['cpk_new'], force: true })
      }
      gridApi.value.onFilterChanged()
    }
  } else if (colId === 'comment') {
    const item = params.value.find(p => p.item_name === event.data.item_name)
    if (item) {
      item.comment = event.newValue
    }
    if (route.query.report_id) {
      saveReportImmediately()
    }
  }
}

// Keep the current scroll position and selected rows when rowData is replaced,
// so applying / restoring limits does not jump back to the first row.
function captureGridViewState() {
  if (!gridApi.value) return null
  const api = gridApi.value
  const state: any = { selectedNames: [], firstRowIndex: null, verticalTop: null, horizontalLeft: null }
  try {
    const selectedRows = typeof api.getSelectedRows === 'function' ? api.getSelectedRows() : []
    state.selectedNames = (selectedRows || []).map((row: any) => row.item_name)
    if (typeof api.getFirstDisplayedRowIndex === 'function') {
      state.firstRowIndex = api.getFirstDisplayedRowIndex()
    }
    if (typeof api.getVerticalPixelRange === 'function') {
      const range = api.getVerticalPixelRange()
      if (range) state.verticalTop = range.top
    }
    if (typeof api.getHorizontalPixelRange === 'function') {
      const range = api.getHorizontalPixelRange()
      if (range) state.horizontalLeft = range.left
    }
  } catch (_) {
    // Best effort only; never block the actual operation.
  }
  return state
}

function applyGridViewState(state: any, immediate = false) {
  if (!state) return
  const restore = () => {
    const api = gridApi.value
    if (!api) return
    try {
      if (state.selectedNames && state.selectedNames.length > 0 && typeof api.forEachNode === 'function') {
        const names = new Set(state.selectedNames)
        api.forEachNode((node: any) => {
          const name = node.data && node.data.item_name
          if (name === undefined) return
          const shouldSelect = names.has(name)
          if (typeof node.setSelected === 'function' && node.isSelected() !== shouldSelect) {
            node.setSelected(shouldSelect)
          }
        })
      }
      if (state.verticalTop !== null && state.verticalTop !== undefined && typeof api.setVerticalScrollPosition === 'function') {
        api.setVerticalScrollPosition(Math.max(0, state.verticalTop))
      } else if (state.firstRowIndex !== null && state.firstRowIndex !== undefined && typeof api.ensureIndexVisible === 'function') {
        api.ensureIndexVisible(state.firstRowIndex, 'top')
      }
      if (state.horizontalLeft !== null && state.horizontalLeft !== undefined && typeof api.setHorizontalScrollPosition === 'function') {
        api.setHorizontalScrollPosition(Math.max(0, state.horizontalLeft))
      }
    } catch (_) {
      // Best effort only.
    }
  }
  if (immediate) restore()
  nextTick(() => {
    restore()
    setTimeout(restore, 80)
  })
}

async function handleRecalc(viewState?: any) {
  const viewStateToRestore = viewState || captureGridViewState()
  const reqData = buildLimitPayload()

  try {
    const res: any = await api.post(`/analysis/multi_lot/recalc_all_limits`, reqData, {
      params: {
        lot_ids: lotIdsStr,
        filter_type: options.value.filter_type,
        sigma: options.value.sigma,
        data_range: 'final'
      }
    })
    
    overallYieldNew.value = res.overall_yield_new
    
    res.items.forEach((item: any) => {
      const row = params.value.find(r => r.item_name === item.item_name)
      if (row) {
        row.fail_new = item.fail_new
        row.yield_new = item.yield_new
      }
    })
    
    if (params.value.length > 0) {
      params.value[0].yield_new = res.overall_yield_new
    }
    
    // Replace the array reference so the computed gridData rebuilds with overall_stats flattened.
    params.value = [...params.value]
    applyGridViewState(viewStateToRestore)

    // Both "Calc" and the Modify_Limit apply flow persist the current limits.
    await saveCustomLimitsToBackend(reqData)
  } catch (e: any) {
    console.error('Failed to recalculate overall yield:', e)
    alert('计算失败: ' + (e.message || e))
  }
}

onMounted(() => {
  window.addEventListener('mouseup', onWindowMouseUp)
  window.addEventListener('keydown', onWindowKeyDown)
  fetchData()
  resumeExportIfPending()
})

onUnmounted(() => {
  window.removeEventListener('mouseup', onWindowMouseUp)
  window.removeEventListener('keydown', onWindowKeyDown)
  if (copyToastTimer) clearTimeout(copyToastTimer)
})
</script>

<style scoped>
.multi-analysis-view {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: #f0f2f5;
  overflow: hidden;
}

.lot-info-bar {
  background: white;
  padding: 12px 16px;
  border-radius: 6px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  flex-shrink: 0;
}

.info-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 24px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.label {
  font-size: 11px;
  color: #999;
}

.value {
  font-size: 13px;
  color: #333;
  font-weight: 500;
}

.editable-name {
  position: relative;
  display: inline-block;
}

.name-input {
  border: 1px solid transparent;
  background: transparent;
  font-size: 13px;
  color: #333;
  font-weight: 500;
  padding: 2px 4px;
  border-radius: 4px;
  width: 120px;
  transition: all 0.2s;
}

.name-input:hover, .name-input:focus {
  border-color: #d9d9d9;
  background: white;
}

.info-item-actions {
  margin-left: 24px;
}

.btn-export {
  background: #52c41a;
  color: white;
  border: none;
  border-radius: 4px;
  padding: 6px 16px;
  cursor: pointer;
  font-size: 13px;
}
.btn-export:hover { background: #73d13d; }
.btn-export:disabled { cursor: not-allowed; opacity: 0.8; }

.main-body {
  flex: 1;
  display: flex;
  gap: 12px;
  overflow: hidden;
}

.options-panel {
  width: 180px;
  background: white;
  border-radius: 6px;
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}

.options-title {
  font-size: 13px;
  font-weight: 600;
  color: #333;
  border-bottom: 1px solid #f0f0f0;
  padding-bottom: 8px;
}

.option-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.option-group label {
  font-size: 12px;
  color: #666;
}

.option-group select,
.option-group input[type="number"] {
  padding: 4px 8px;
  border: 1px solid #d9d9d9;
  border-radius: 4px;
  font-size: 12px;
}

.radio-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.radio-group.row {
  flex-direction: row;
  gap: 12px;
}

.radio-group label {
  font-size: 12px;
  color: #444;
  display: flex;
  align-items: center;
  gap: 4px;
}

.content-area {
  flex: 1;
  background: white;
  border-radius: 6px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  position: relative;
}

.table-area {
  flex: 1;
  position: relative;
  user-select: none;
}

.loading-overlay {
  position: absolute;
  inset: 0;
  background: rgba(255,255,255,0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10;
  color: #999;
  font-size: 14px;
}

:deep(.ag-floating-filter-button) {
  display: none !important;
}

:deep(.lot-header-label) {
  cursor: text;
  display: inline-flex;
  align-items: center;
  max-width: 100%;
}

.rename-dialog-mask {
  position: fixed;
  inset: 0;
  z-index: 2000;
  background: rgba(0,0,0,0.12);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 120px;
}

.rename-dialog {
  width: 280px;
  background: #fff;
  border: 1px solid #d9d9d9;
  border-radius: 6px;
  box-shadow: 0 8px 24px rgba(0,0,0,0.16);
  padding: 12px;
}

.rename-title {
  font-size: 13px;
  font-weight: 600;
  color: #333;
  margin-bottom: 8px;
}

.rename-input {
  width: 100%;
  height: 28px;
  border: 1px solid #d9d9d9;
  border-radius: 4px;
  padding: 4px 8px;
  font-size: 13px;
  box-sizing: border-box;
}

.rename-input:focus {
  border-color: #1890ff;
  outline: none;
}

.rename-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.rename-btn {
  border: 1px solid #d9d9d9;
  border-radius: 4px;
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
  cursor: pointer;
  background: #fff;
}

.rename-btn.primary {
  color: white;
  border-color: #1890ff;
  background: #1890ff;
}

.rename-btn.secondary:hover {
  border-color: #1890ff;
  color: #1890ff;
}
:deep(.editable-cell) {
  background-color: #f6ffed !important;
  cursor: pointer;
}
:deep(.ag-cell.limit-original-cell) {
  background-color: #ffffff !important;
}
:deep(.ag-cell.limit-wider-cell) {
  color: #f5222d !important;
  font-weight: 600;
}
:deep(.ag-cell.limit-tighter-cell) {
  color: #389e0d !important;
  font-weight: 600;
}
:deep(.ag-cell.cell-range-selected) {
  background-color: rgba(24, 144, 255, 0.18) !important;
  box-shadow: inset 0 0 0 1px rgba(24, 144, 255, 0.45);
}
.copy-toast {
  position: absolute;
  bottom: 16px;
  right: 24px;
  background: rgba(0, 0, 0, 0.78);
  color: #fff;
  padding: 6px 14px;
  border-radius: 4px;
  font-size: 12px;
  pointer-events: none;
  z-index: 99;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

.save-report-btn {
  background: #1890ff !important;
  color: white !important;
}
.save-report-btn:hover {
  background: #40a9ff !important;
}
.save-report-btn.saved {
  background: #52c41a !important;
}
.save-report-btn.saved:hover {
  background: #73d13d !important;
}
.modify-limit-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: #faad14;
  color: #ffffff;
  padding: 7px 12px;
  border-radius: 4px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  user-select: none;
}

.modify-limit-toggle:hover {
  background-color: #ffc53d;
}

</style>
