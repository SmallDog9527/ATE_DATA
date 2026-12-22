

<template>
  <div class="analysis-view">
    <!-- 顶部LOT信息栏 -->
    <div class="lot-info-bar" v-if="lotInfo">
      <div class="info-grid">
        <div class="info-item">
          <span class="label">名称</span>
          <span class="value">{{ lotInfo.filename }}</span>
        </div>
        <div class="info-item">
          <span class="label">程序</span>
          <span class="value">{{ lotInfo.program }}</span>
        </div>
        <div class="info-item">
          <span class="label">LOT</span>
          <span class="value">{{ lotInfo.lot_id }}_{{ lotInfo.wafer_id }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试机</span>
          <span class="value">{{ lotInfo.test_machine }}</span>
        </div>
        <div class="info-item">
          <span class="label">工位数</span>
          <span class="value">{{ lotInfo.station_count }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试项数</span>
          <span class="value">{{ itemCount }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试数量</span>
          <span class="value">{{ lotInfo.die_count }}</span>
        </div>
        <div class="info-item">
          <span class="label">测试PASS</span>
          <span class="value">{{ lotInfo.pass_count }}</span>
        </div>
        <div class="info-item">
          <span class="label">良率</span>
          <span class="value" :style="yieldColor(lotInfo.yield_rate)">
            {{ lotInfo.yield_rate ? (lotInfo.yield_rate * 100).toFixed(2) + '%' : '-' }}
          </span>
        </div>
        <div class="info-item">
          <span class="label">测试阶段</span>
          <span class="value">{{ lotInfo.data_type }}</span>
        </div>
        <div class="info-item">
            <span class="label">测试日期</span>
            <span class="value">{{ formatDate(lotInfo.test_date) }}</span>
        </div>
        <div class="info-item-actions">
          <button class="btn-bin" @click="openAiAnalysis">🤖 AI分析{{ selectedParams.length ? ` (${selectedParams.length})` : '' }}</button>
          <button class="btn-bin" @click="openBinAnalysis">📊 BIN分析</button>
          <button 
            class="btn-bin" 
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
            class="btn-bin save-report-btn" 
            :class="{ saved: isSavedReport }" 
            style="margin-left: 36px;"
            @click="handleSaveToReport"
          >
            {{ isSavedReport ? '💾 已保存到报表' : '💾 保存到报表中心' }}
          </button>
          
          <template v-if="options.mean_limit === 'hide'">
            <button class="btn-bin" style="margin-left: 120px;" @click="triggerExportLimit">📤 导出 Limit</button>
            <button class="btn-bin" @click="triggerImportLimit">📥 导入 Limit</button>
            <button class="btn-bin" @click="toggleFilterEdited">
              {{ filterEditedOnly ? '🔍 显示全部' : '🔍 仅看已修改' }}
            </button>
            <button class="btn-bin" style="background-color: #1890ff; color: white;" @click="handleRecalc">🧮 Calc</button>
            <span v-if="overallYieldNew !== null" style="font-size: 13px; font-weight: bold; color: #1890ff; margin-left: 8px; white-space: nowrap;">
              重算总良率: {{ (overallYieldNew * 100).toFixed(2) }}%
            </span>
            <input type="file" ref="limitFileInput" style="display: none" @change="onLimitFileSelected" />
          </template>
        </div>
      </div>
    </div>

    <!-- 主体：左侧Options + 右侧图表 + 底部表格 -->
    <div class="main-body">
      <!-- 左侧Options面板 -->
      <div class="options-panel">
        <div class="options-title">Options</div>

        <div class="option-group">
          <label>Filter</label>
          <select v-model="options.filter_type">
            <option value="all">All Data</option>
            <option value="robust">Robust Data</option>
            <option value="filter_by_limit">Filter By Limit</option>
            <option value="pass">Filter By Pass</option>
            <option value="filter_by_sigma">Filter by Sigma</option>
          </select>
        </div>

        <div class="option-group" v-if="options.filter_type === 'filter_by_sigma'">
          <label>Sigma</label>
          <input v-model.number="options.sigma" type="number" step="0.5" min="1" max="6" />
        </div>

        <div class="option-group">
          <label>DataRange</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.data_range" value="final" /> Final</label>
            <label><input type="radio" v-model="options.data_range" value="original" /> Original</label>
          </div>
        </div>

        <div class="option-group">
          <label>chars_row</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.chars_row" :value="1" /> 1</label>
            <label :style="{ opacity: isBothExportMode ? 0.5 : 1, cursor: isBothExportMode ? 'not-allowed' : 'pointer' }">
              <input type="radio" v-model="options.chars_row" :value="3" :disabled="isBothExportMode" /> 3
            </label>
            <label :style="{ opacity: isBothExportMode ? 0.5 : 1, cursor: isBothExportMode ? 'not-allowed' : 'pointer' }">
              <input type="radio" v-model="options.chars_row" :value="5" :disabled="isBothExportMode" /> 5
            </label>
          </div>
        </div>

        <div class="option-group">
          <label>Delta Site (%)</label>
          <input 
            v-model.number="options.delta_site" 
            type="number" 
            step="0.1" 
            min="0" 
          />
        </div>
        <div class="option-group">
          <label>Site_mode</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.site_mode" value="site" /> SITE</label>
            <label><input type="radio" v-model="options.site_mode" value="lot" /> LOT</label>
          </div>
        </div>

        <div class="option-group">
          <label>Export_mode</label>
          <div class="radio-group row">
            <label><input type="checkbox" v-model="options.export_hist" @change="handleExportModeChange('hist')" /> hist</label>
            <label><input type="checkbox" v-model="options.export_scatter" @change="handleExportModeChange('scatter')" /> scatter</label>
          </div>
        </div>

        <div class="option-group" v-if="options.export_scatter">
          <label>Scatter Y-Axis</label>
          <div class="radio-group row">
            <label><input type="radio" v-model="options.scatter_y_mode" value="auto" /> auto</label>
            <label><input type="radio" v-model="options.scatter_y_mode" value="limit" /> limit</label>
            <label><input type="radio" v-model="options.scatter_y_mode" value="sigma" /> sigma</label>
          </div>
          <div v-if="options.scatter_y_mode === 'sigma'" style="margin-top: 6px; display: flex; align-items: center; gap: 6px;">
            <span style="font-size: 12px; color: #555;">N =</span>
            <input
              v-model.number="options.scatter_sigma_n"
              type="number"
              min="1"
              max="10"
              step="0.5"
              style="width: 60px; padding: 2px 6px; border: 1px solid #d9d9d9; border-radius: 4px; font-size: 12px;"
            />
          </div>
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
              <button class="btn-bin" style="padding: 3px 12px;" @click="applyNsigmaLimits">应用</button>
              <button class="btn-bin" style="width: 100%; margin-top: 16px; padding: 3px 12px; background-color: #faad14;" @click="restoreOriginalLimits">恢复原来</button>
              <span v-if="modifyLimitStatus" style="width: 100%; font-size: 12px; color: #1890ff;">{{ modifyLimitStatus }}</span>
            </div>
          </template>
        </div>
    </div>

      <!-- 右侧内容区 -->
      <div class="content-area">
        <!-- 参数表格 -->
        <div class="table-area" ref="tableAreaRef">
          <ag-grid-vue
            class="ag-theme-alpine"
            :theme="'legacy'"
            :rowData="testItems"
            :columnDefs="columnDefs"
            :defaultColDef="defaultColDef"
            rowSelection="multiple"
            :suppressRowClickSelection="true"
            style="width:100%;height:100%"
            @grid-ready="onGridReady"
            @selection-changed="onSelectionChanged"
            @cell-clicked="onCellClicked"
            @cell-mouse-down="onCellMouseDown"
            @cell-mouse-over="onCellMouseOver"
            @body-scroll="updateRangeHighlight"
            @cell-value-changed="onCellValueChanged"
            :isExternalFilterPresent="isExternalFilterPresent"
            :doesExternalFilterPass="doesExternalFilterPass"
          />
          <div v-if="copyToast" class="copy-toast">{{ copyToast }}</div>
        </div>
      </div>
    </div>

    <AiDataAnalysisPanel
      ref="aiPanelRef"
      :targetKey="`lot_${lotId}`"
      modeType="single"
      :lotInfo="lotInfo"
      :testItems="testItems"
      :selectedParams="selectedParams"
      :options="options"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch, nextTick, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AgGridVue } from 'ag-grid-vue3'
import * as echarts from 'echarts'
import ExcelJS from 'exceljs'
import { saveAs } from 'file-saver'
import api from '@/api'
import { fmtDateTz } from '@/utils/dateUtils'
import AiDataAnalysisPanel from '@/components/AiDataAnalysisPanel.vue'

const route = useRoute()
const router = useRouter()
const lotId = ref<number>(Number(route.params.id))

const selectedParams = ref<any[]>([])
const aiPanelRef = ref<any>(null)

function onSelectionChanged() {
  if (!gridApi.value) return
  selectedParams.value = gridApi.value.getSelectedRows
    ? gridApi.value.getSelectedRows()
    : gridApi.value.getSelectedNodes().map((n: any) => n.data)
}

function openAiAnalysis() {
  aiPanelRef.value?.openOrTriggerAnalysis()
}

const openBinAnalysis = () => {
  const url = router.resolve(`/lot/${lotId.value}/bin`).href
  window.open(url, '_blank')
}

const lotInfo = ref<any>(null)
const testItems = ref<any[]>([])
const itemCount = ref(0)
const gridApi = ref<any>(null)

function onGridReady(params: any) {
  gridApi.value = params.api
}

const options = ref({
  filter_type: 'all',
  data_range: 'final',
  sigma: 3,
  chars_row: 3,
  delta_site: 3,
  mean_limit: 'show',
  site_mode: 'site',
  export_hist: true,
  export_scatter: false,
  scatter_y_mode: 'auto',
  scatter_sigma_n: 6,
  modify_limit_enabled: false,
  modify_limit_method: 'nsigma',
  modify_limit_n: 6,
})

const modifyLimitStatus = ref('')

function toggleModifyLimit() {
  options.value.modify_limit_enabled = !options.value.modify_limit_enabled
  handleModifyLimitToggle()
}

function handleModifyLimitToggle() {
  // Modify_Limit replaces the old Mean_limit switch: enabling it shows the
  // LL_new / UL_new columns, disabling it restores the default per-site stats table.
  options.value.mean_limit = options.value.modify_limit_enabled ? 'hide' : 'show'
  modifyLimitStatus.value = ''
}

const isBothExportMode = computed(() => options.value.export_hist && options.value.export_scatter)

watch(isBothExportMode, (val) => {
  if (val) {
    options.value.chars_row = 1
  }
})

function handleExportModeChange(type: 'hist' | 'scatter') {
  if (!options.value.export_hist && !options.value.export_scatter) {
    if (type === 'hist') {
      options.value.export_hist = true
    } else {
      options.value.export_scatter = true
    }
  }
}

const exporting = ref(false)
const exportProgress = ref(0)
const exportTaskId = ref("")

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
      suppressHeaderMenuButton: false,
      suppressHeaderFilterButton: false,
      floatingFilterComponentParams: { suppressFilterButton: true }
    },
    {
      headerName: 'Bin',
      field: 'first_fail_bin',
      width: 70,
      pinned: 'left',
      cellStyle: { fontWeight: 'bold', color: '#f5222d' },
      filter: 'agNumberColumnFilter',
      filterParams: {
        filterOptions: ['equals', 'lessThan', 'greaterThan'],
        defaultOption: 'equals',
      },
      floatingFilter: true,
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
      suppressHeaderMenuButton: false,
      suppressHeaderFilterButton: false,
      floatingFilterComponentParams: { suppressFilterButton: true }
    },
    { headerName: 'L.Limit', field: 'lower_limit', width: 100 },
    { headerName: 'U.Limit', field: 'upper_limit', width: 100 },
    { headerName: 'Units', field: 'unit', width: 80 },
    { headerName: 'Min', field: 'min_val', width: 100 },
    { headerName: 'Max', field: 'max_val', width: 100 },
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
      valueFormatter: (p: any) => p.value ? (p.value * 100).toFixed(3) + '%' : '0%'
    },
    {
      headerName: 'Yield',
      field: 'yield_rate',
      width: 90,
      valueFormatter: (p: any) => p.value ? (p.value * 100).toFixed(2) + '%' : '-'
    },
    { headerName: 'Mean', field: 'mean', width: 100, valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-' },
    { headerName: 'Stdev', field: 'stdev', width: 100, valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-' },
    { headerName: 'CPU', field: 'cpu', width: 90, valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-' },
    { headerName: 'CPL', field: 'cpl', width: 90, valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-' },
    {
      headerName: 'CPK',
      field: 'cpk',
      width: 90,
      valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-',
      cellStyle: (p: any) => {
        if (p.value === null || p.value === undefined) return {}
        if (p.value < 1.0) return { color: 'red', fontWeight: 'bold' }
        if (p.value < 1.33) return { color: 'orange' }
        return {}
      }
    },
  ];

  if (options.value.mean_limit === 'show') {
    // Find unique sites from testItems
    const siteKeys = new Set<string>();
    testItems.value.forEach(item => {
      Object.keys(item).forEach(key => {
        if (key.startsWith('mean_s')) {
          siteKeys.add(key);
        }
      });
    });

    const sortedSiteKeys = Array.from(siteKeys).sort((a, b) => {
      const numA = parseInt(a.replace('mean_s', ''));
      const numB = parseInt(b.replace('mean_s', ''));
      return numA - numB;
    });

    sortedSiteKeys.forEach(key => {
      const siteNum = key.replace('mean_s', '');
      baseDefs.push({
        headerName: `Mean_S${siteNum}`,
        field: key,
        width: 110,
        valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-',
        cellStyle: (params: any) => {
          const val = params.value;
          if (val === null || val === undefined || typeof val !== 'number' || isNaN(val)) {
            return {};
          }
          const validValues = sortedSiteKeys
            .map(k => params.data?.[k])
            .filter(v => v !== null && v !== undefined && typeof v === 'number' && !isNaN(v));
          if (validValues.length < 2) return {};
          const maxVal = Math.max(...validValues);
          const minVal = Math.min(...validValues);
          if (maxVal === minVal) return {};
          if (Math.abs(val - maxVal) < 1e-9) {
            return { color: 'red', fontWeight: 'bold' };
          }
          if (Math.abs(val - minVal) < 1e-9) {
            return { color: 'green', fontWeight: 'bold' };
          }
          return {};
        }
      });
    });

    // Add the Delta and Percentage columns
    if (sortedSiteKeys.length > 0) {
      baseDefs.push({
        headerName: 'Mean Delta',
        field: 'mean_delta',
        width: 120,
        valueGetter: (params: any) => {
          const values = sortedSiteKeys.map(k => params.data[k]).filter(v => v !== null && v !== undefined);
          if (values.length < 2) return null;
          return Math.max(...values) - Math.min(...values);
        },
        valueFormatter: (p: any) => p.value?.toFixed(4) ?? '-',
        cellStyle: (params: any) => {
          const delta = params.value;
          const allSiteMean = params.data.mean;
          const deltaSitePct = options.value.delta_site / 100;
          if (delta !== null && allSiteMean !== null && delta > Math.abs(allSiteMean * deltaSitePct)) {
            return { color: 'red', fontWeight: 'bold' };
          }
          return {};
        }
      });

      baseDefs.push({
        headerName: 'Mean_%',
        colId: 'mean_pct',
        width: 100,
        valueGetter: (params: any) => {
          const delta = params.getValue('mean_delta');
          const allSiteMean = params.data.mean;
          if (delta === null || allSiteMean === null || allSiteMean === undefined) return null;
          if (Math.abs(allSiteMean) < 0.05) return 0;
          return delta / allSiteMean;
        },
        valueFormatter: (p: any) => p.value !== null ? (p.value * 100).toFixed(2) + '%' : '-'
      });
    }
  } else {
    // If mean_limit is 'hide', add the 4 new columns: LL_new, UL_new, fail_new, yield_new
    baseDefs.push(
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
        valueFormatter: (p: any) => p.value !== null && p.value !== undefined ? Number(p.value).toFixed(4) : '-',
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

  // Rightmost Comment column (default width: 200px, editable)
  baseDefs.push({
    headerName: 'Comment',
    field: 'comment',
    width: 200,
    editable: true,
    cellClass: 'editable-cell',
    filter: true,
    floatingFilter: true,
    suppressHeaderMenuButton: false,
    suppressHeaderFilterButton: false,
    floatingFilterComponentParams: { suppressFilterButton: true }
  });

  return baseDefs;
});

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

  testItems.value.forEach(row => {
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
  saveAs(blob, `Limit_Export_Lot_${lotId.value}.xlsx`)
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

      const row = testItems.value.find(item => item.item_name === itemName)
      if (row) {
        if (!isNaN(Number(llNew)) && llNewStr !== '') row.ll_new = llNew
        else if (llNewStr === '') row.ll_new = null

        if (!isNaN(Number(ulNew)) && ulNewStr !== '') row.ul_new = ulNew
        else if (ulNewStr === '') row.ul_new = null
      }
    })

    const viewState = captureGridViewState()
    refreshGridRows(viewState)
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
  return testItems.value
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
    await api.post(`/analysis/lot/${lotId.value}/save_custom_limits`, reqData)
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

function refreshGridRows(viewState?: any) {
  if (!gridApi.value) return
  const state = viewState || captureGridViewState()
  if (typeof gridApi.value.setGridOption === 'function') {
    gridApi.value.setGridOption('rowData', testItems.value)
  } else if (typeof gridApi.value.setRowData === 'function') {
    gridApi.value.setRowData(testItems.value)
  } else {
    gridApi.value.refreshCells()
  }
  applyGridViewState(state, true)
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
  const targetRows = selectedRows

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
      const osMean = row.mean === null || row.mean === undefined || row.mean === '' ? NaN : Number(row.mean)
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

    const rawMean = row.mean
    const rawStdev = row.stdev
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
  refreshGridRows(viewState)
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
  const targetRows = testItems.value.filter((row: any) => selectedNames.has(row.item_name))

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
  refreshGridRows(viewState)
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

const isSavedReport = computed(() => !!route.query.report_id)
const currentReportConfig = ref<any>({})

async function saveItemCommentsToBackend() {
  const commentsMap: Record<string, string> = {}
  testItems.value.forEach(row => {
    if (row.comment && row.comment.trim()) {
      commentsMap[row.item_name] = row.comment.trim()
    }
  })
  try {
    await api.post(`/analysis/lot/${lotId.value}/item_comments`, commentsMap)
  } catch (e) {
    console.error('Failed to save item comments:', e)
  }
}

let autoSaveReportTimeout: any = null

async function saveReportImmediately() {
  const reportId = route.query.report_id
  if (!reportId) return

  if (autoSaveReportTimeout) {
    clearTimeout(autoSaveReportTimeout)
    autoSaveReportTimeout = null
  }

  const commentsMap: Record<string, string> = {}
  testItems.value.forEach(row => {
    if (row.comment && row.comment.trim()) {
      commentsMap[row.item_name] = row.comment.trim()
    }
  })

  const configData = {
    ...currentReportConfig.value,
    comments: commentsMap,
    options: options.value,
    lot_id: lotId.value,
  }

  const commentSummary = Object.entries(commentsMap).map(([k, v]) => `${k}: ${v}`).join('\n')

  try {
    await api.put(`/reports/${reportId}`, {
      product_name: (lotInfo.value?.product_name || '').trim() || undefined,
      comment: commentSummary || undefined,
      config_data: configData
    })
    currentReportConfig.value = configData
    console.log('Param analysis report auto-saved to DB')
  } catch (err: any) {
    console.error('Failed to save report comments:', err)
  }
}

async function handleSaveToReport() {
  const name = lotInfo.value ? (lotInfo.value.filename || `Lot_${lotId.value}`) : `Lot_${lotId.value}`
  const prod = (lotInfo.value?.product_name || '').trim()
  
  const commentsMap: Record<string, string> = {}
  testItems.value.forEach(row => {
    if (row.comment && row.comment.trim()) {
      commentsMap[row.item_name] = row.comment.trim()
    }
  })

  const commentSummary = Object.entries(commentsMap).map(([k, v]) => `${k}: ${v}`).join('\n')

  const configData = {
    comments: commentsMap,
    options: options.value,
    lot_id: lotId.value,
  }

  const currentUrl = new URL(window.location.href)

  try {
    const res: any = await api.post('/reports', {
      name: `${name}_ParamAnalysis`,
      product_name: prod,
      url: currentUrl.toString(),
      type: 'Param Analysis',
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

function onCellValueChanged(event: any) {
  const colId = event.column.getColId()
  if (colId === 'll_new' || colId === 'ul_new') {
    saveCustomLimitsToBackend()
    if (gridApi.value) {
      if (typeof gridApi.value.refreshCells === 'function') {
        gridApi.value.refreshCells({ columns: ['cpk_new'], force: true })
      }
      gridApi.value.onFilterChanged()
    }
  } else if (colId === 'comment') {
    saveItemCommentsToBackend()
    if (route.query.report_id) {
      saveReportImmediately()
    }
  }
}

async function handleRecalc(viewState?: any) {
  const viewStateToRestore = viewState || captureGridViewState()
  const reqData = buildLimitPayload()

  try {
    const res: any = await api.post(`/analysis/lot/${lotId.value}/recalc_all_limits`, reqData, {
      params: {
        filter_type: options.value.filter_type,
        sigma: options.value.sigma,
        data_range: options.value.data_range
      }
    })
    
    overallYieldNew.value = res.overall_yield_new
    
    res.items.forEach((item: any) => {
      const row = testItems.value.find(r => r.item_name === item.item_name)
      if (row) {
        row.fail_new = item.fail_new
        row.yield_new = item.yield_new
      }
    })
    
    if (testItems.value.length > 0) {
      testItems.value[0].yield_new = res.overall_yield_new
    }
    
    if (gridApi.value) {
      if (typeof gridApi.value.setGridOption === 'function') {
        gridApi.value.setGridOption('rowData', testItems.value)
      } else if (typeof gridApi.value.setRowData === 'function') {
        gridApi.value.setRowData(testItems.value)
      } else {
        gridApi.value.refreshCells()
      }
    }
    applyGridViewState(viewStateToRestore, true)

    // Both "Calc" and the Modify_Limit apply flow persist the current limits.
    await saveCustomLimitsToBackend(reqData)
  } catch (e: any) {
    console.error('Failed to recalculate overall yield:', e)
    alert('计算失败: ' + (e.message || e))
  }
}

async function fetchLotInfo() {
  lotInfo.value = await api.get(`/analysis/lot/${lotId.value}/info`)
}

async function fetchItems() {
  const data: any[] = await api.get(`/analysis/lot/${lotId.value}/items_summary`, {
    params: { 
      filter_type: options.value.filter_type,
      sigma: options.value.sigma,
      data_range: options.value.data_range
    }
  })
  
  // Load saved custom limits
  try {
    const savedLimits: any[] = await api.get(`/analysis/lot/${lotId.value}/custom_limits`)
    if (savedLimits && savedLimits.length > 0) {
      savedLimits.forEach((lim: any) => {
        const matched = data.find(item => item.item_name === lim.item_name)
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
        data.forEach(item => {
          if (reportComments[item.item_name] !== undefined) {
            item.comment = reportComments[item.item_name]
          }
        })
        if (!report.product_name && lotInfo.value?.product_name) {
          try {
            await api.put(`/reports/${route.query.report_id}`, {
              product_name: lotInfo.value.product_name
            })
          } catch (e) {}
        }
      }
    } catch (e) {
      console.error('Failed to fetch report detail:', e)
    }
  }

  testItems.value = [...data]
  itemCount.value = data.length

  // Auto-set site_mode: >8 sites -> LOT, <=8 sites -> SITE
  const siteKeys = new Set<string>()
  data.forEach((item: any) => {
    Object.keys(item).forEach(key => {
      if (key.startsWith('mean_s')) siteKeys.add(key)
    })
  })
  const siteCount = siteKeys.size
  options.value.site_mode = siteCount > 8 ? 'lot' : 'site'

  // Auto-calculate yield if custom limits are loaded
  const hasCustom = data.some(row => (row.ll_new !== null && row.ll_new !== undefined && row.ll_new !== '') || (row.ul_new !== null && row.ul_new !== undefined && row.ul_new !== ''))
  if (hasCustom) {
    nextTick(() => {
      handleRecalc()
    })
  }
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

  exporting.value = true
  exportProgress.value = 0
  
  try {
    // 1. 发起导出
    const exportModeVal = isBothExportMode.value ? 'both' : (options.value.export_scatter ? 'scatter' : 'hist')
    const startRes: any = await api.post(`/analysis/lot/${lotId.value}/export_items/start`, null, {
      params: { 
        filter_type: options.value.filter_type,
        sigma: options.value.sigma,
        data_range: options.value.data_range,
        chars_row: isBothExportMode.value ? 1 : options.value.chars_row,
        delta_site: options.value.delta_site,
        site_mode: options.value.site_mode,
        selected_items: selectedItems,
        export_mode: exportModeVal,
        scatter_y_mode: options.value.scatter_y_mode,
        scatter_sigma_n: options.value.scatter_sigma_n
      }
    })
    
    const taskId = startRes.task_id
    exportTaskId.value = taskId
    sessionStorage.setItem(`analysis_export_task_${lotId.value}`, taskId)

    // 2. ????
    const pollInterval = setInterval(async () => {
      try {
        const statusRes: any = await api.get(`/analysis/export_items/status/${taskId}`)
        const { status, progress, error, filename: resFilename } = statusRes
        
        if (status === 'completed') {
          clearInterval(pollInterval)
          exportProgress.value = 100
          
          // 3. 下载文件
          const downloadRes: any = await api.get(`/analysis/export_items/download/${taskId}`, {
            responseType: 'blob'
          })
          
          // api拦截器在responseType==='blob'时返回完整response对象，downloadRes.data才是Blob
          const blobData = downloadRes.data instanceof Blob ? downloadRes.data : new Blob([downloadRes.data])
          const url = window.URL.createObjectURL(blobData)
          const link = document.createElement('a')
          link.href = url
          // 使用后端返回的规范文件名 (含 .zip), 回退到默认名
          link.setAttribute('download', resFilename || `LOT_${lotId.value}_Report_${options.value.filter_type}.zip`)
          document.body.appendChild(link)
          link.click()
          document.body.removeChild(link)
          window.URL.revokeObjectURL(url)
          
          setTimeout(() => {
            exporting.value = false
          }, 1000)
        } else if (status === 'failed') {
          clearInterval(pollInterval)
          console.error('Export failed:', error)
          alert('????: ' + error)
          exporting.value = false
        } else {
          exportProgress.value = progress
        }
      } catch (err) {
        clearInterval(pollInterval)
        console.error('Polling failed:', err)
        exporting.value = false
      }
    }, 1000)

  } catch (error) {
    console.error('Export failed to start', error)
    alert('??????')
    exporting.value = false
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
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.closest('.ag-selection-checkbox'))) {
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
  // 只有 TestItem 列才跳转
  if (params.colDef.field !== 'item_name') return;

  const paramName = params.data.item_name;
  if (paramName) {
    const url = router.resolve(`/lot/${lotId.value}/param/${encodeURIComponent(paramName)}`).href;
    window.open(url, '_blank');
  }
}

watch([
  () => options.value.filter_type,
  () => options.value.sigma,
  () => options.value.data_range
], () => {
  fetchItems()
})

function yieldColor(val: number) {
  if (!val) return {}
  if (val < 0.8) return { color: 'red' }
  if (val < 0.95) return { color: 'orange' }
  return { color: 'green' }
}

function formatDate(d: string) {
  return fmtDateTz(d) || '-'
}

async function resumeExportTask(taskId: string) {
  try {
    const statusRes: any = await api.get(`/analysis/export_items/status/${taskId}`)
    exportProgress.value = statusRes.progress || 0
    if (statusRes.status === 'processing') {
      exporting.value = true
      const pollInterval = setInterval(async () => {
        try {
          const res: any = await api.get(`/analysis/export_items/status/${taskId}`)
          exportProgress.value = res.progress || 0
          if (res.status === 'completed' || res.status === 'failed') {
            clearInterval(pollInterval)
            exporting.value = false
          }
        } catch {
          clearInterval(pollInterval)
          exporting.value = false
        }
      }, 1000)
    }
  } catch {
    exportTaskId.value = ''
  }
}

onMounted(async () => {
  window.addEventListener('mouseup', onWindowMouseUp)
  window.addEventListener('keydown', onWindowKeyDown)
  await fetchLotInfo()
  await fetchItems()
  const savedTaskId = sessionStorage.getItem(`analysis_export_task_${lotId.value}`)
  if (savedTaskId) {
    exportTaskId.value = savedTaskId
    await resumeExportTask(savedTaskId)
  }
})

onUnmounted(() => {
  window.removeEventListener('mouseup', onWindowMouseUp)
  window.removeEventListener('keydown', onWindowKeyDown)
  if (copyToastTimer) clearTimeout(copyToastTimer)
})
</script>

<style scoped>
.analysis-view {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.lot-info-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.info-item-actions {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  margin-left: 24px;
  padding-bottom: 2px;
}

.btn-bin {
  background: #52c41a;
  color: white;
  border: none;
  border-radius: 4px;
  padding: 6px 16px;
  cursor: pointer;
  font-size: 13px;
}

.btn-bin:hover { background: #73d13d; }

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
  gap: 16px;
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
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
}

.top-charts {
  display: flex;
  gap: 12px;
  flex-shrink: 0;
}

.chart-box {
  flex: 1;
  background: white;
  border-radius: 6px;
  padding: 8px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
}

.table-area {
  flex: 1;
  background: white;
  border-radius: 6px;
  overflow: hidden;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  position: relative;
  user-select: none;
}
.ag-theme-alpine {
  --ag-font-size: 13px;
  --ag-grid-size: 4px;
}

:deep(.ag-floating-filter-button) {
  display: none !important;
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
</style>
