<template>
  <div ref="triggerWrapRef" class="searchable-param-select">
    <button
      type="button"
      class="sps-trigger"
      :class="{ open: isOpen }"
      :title="selectedLabel || placeholder"
      @click="toggleOpen"
    >
      <span class="sps-trigger-text">{{ selectedLabel || placeholder }}</span>
      <span class="sps-arrow">{{ isOpen ? '▴' : '▾' }}</span>
    </button>

    <Teleport to="body">
      <div
        v-if="isOpen"
        ref="dropdownRef"
        class="sps-dropdown"
        :style="dropdownStyle"
        @mousedown.stop
      >
        <div class="sps-search-row">
          <span class="sps-search-icon">🔍</span>
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            class="sps-search-input"
            :placeholder="searchPlaceholder"
            @keydown.down.prevent="moveActive(1)"
            @keydown.up.prevent="moveActive(-1)"
            @keydown.enter.prevent="selectActive"
            @keydown.esc.prevent="closeDropdown"
          />
          <button
            v-if="searchQuery"
            type="button"
            class="sps-clear-btn"
            title="清空搜索"
            @click="clearSearch"
          >
            ×
          </button>
          <span class="sps-count">{{ filteredOptions.length }}/{{ options.length }}</span>
        </div>

        <div ref="listRef" class="sps-list">
          <div
            v-for="(opt, idx) in filteredOptions"
            :key="opt.value"
            :ref="el => setOptionRef(el, idx)"
            class="sps-option"
            :class="{
              selected: opt.value === modelValue,
              active: idx === activeIndex
            }"
            :title="opt.label"
            @mouseenter="activeIndex = idx"
            @click="selectOption(opt.value)"
          >
            <span class="sps-option-text">{{ opt.label }}</span>
            <span v-if="opt.value === modelValue" class="sps-check">✓</span>
          </div>
          <div v-if="!filteredOptions.length" class="sps-empty">
            无匹配参数
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'

export interface ParamSelectOption {
  value: string
  label: string
}

const props = withDefaults(defineProps<{
  modelValue: string
  options: ParamSelectOption[]
  placeholder?: string
  searchPlaceholder?: string
}>(), {
  placeholder: '选择参数',
  searchPlaceholder: '输入编号或参数名搜索...',
})

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'change', value: string): void
}>()

const triggerWrapRef = ref<HTMLElement | null>(null)
const dropdownRef = ref<HTMLElement | null>(null)
const searchInputRef = ref<HTMLInputElement | null>(null)
const listRef = ref<HTMLElement | null>(null)
const optionRefs = ref<Record<number, HTMLElement | null>>({})

const isOpen = ref(false)
const searchQuery = ref('')
const activeIndex = ref(0)
const dropdownStyle = ref<Record<string, string>>({})

const selectedLabel = computed(() => {
  const found = props.options.find(o => o.value === props.modelValue)
  return found ? found.label : props.modelValue
})

const filteredOptions = computed(() => {
  const raw = searchQuery.value.trim().toLowerCase()
  if (!raw) return props.options
  const tokens = raw.split(/\s+/).filter(Boolean)
  return props.options.filter(opt => {
    const target = opt.label.toLowerCase()
    return tokens.every(tk => target.includes(tk))
  })
})

function setOptionRef(el: unknown, idx: number) {
  optionRefs.value[idx] = el as HTMLElement | null
}

function updatePosition() {
  const triggerEl = triggerWrapRef.value
  if (!triggerEl) return
  const rect = triggerEl.getBoundingClientRect()
  const viewportW = window.innerWidth
  const viewportH = window.innerHeight
  const width = Math.min(Math.max(rect.width, 320), Math.min(480, viewportW - 16))

  let left = rect.left
  if (left + width > viewportW - 8) {
    left = Math.max(8, viewportW - width - 8)
  }

  const spaceBelow = viewportH - rect.bottom - 12
  const spaceAbove = rect.top - 12
  const openUpward = spaceBelow < 220 && spaceAbove > spaceBelow
  const maxListH = Math.max(140, Math.min(340, (openUpward ? spaceAbove : spaceBelow) - 44))

  if (openUpward) {
    dropdownStyle.value = {
      position: 'fixed',
      left: `${left}px`,
      bottom: `${viewportH - rect.top + 4}px`,
      width: `${width}px`,
      '--sps-list-max-h': `${maxListH}px`,
    }
  } else {
    dropdownStyle.value = {
      position: 'fixed',
      left: `${left}px`,
      top: `${rect.bottom + 4}px`,
      width: `${width}px`,
      '--sps-list-max-h': `${maxListH}px`,
    }
  }
}

function scrollOptionIntoView(idx: number) {
  nextTick(() => {
    const el = optionRefs.value[idx]
    if (el) {
      el.scrollIntoView({ block: 'nearest' })
    }
  })
}

function openDropdown() {
  searchQuery.value = ''
  optionRefs.value = {}
  isOpen.value = true
  updatePosition()

  const selIdx = filteredOptions.value.findIndex(o => o.value === props.modelValue)
  activeIndex.value = selIdx >= 0 ? selIdx : 0

  nextTick(() => {
    searchInputRef.value?.focus()
    if (selIdx >= 0) {
      scrollOptionIntoView(selIdx)
    }
  })

  document.addEventListener('mousedown', handleOutsideClick, true)
  window.addEventListener('resize', updatePosition)
  window.addEventListener('scroll', handleWindowScroll, true)
}

function closeDropdown() {
  if (!isOpen.value) return
  isOpen.value = false
  searchQuery.value = ''
  document.removeEventListener('mousedown', handleOutsideClick, true)
  window.removeEventListener('resize', updatePosition)
  window.removeEventListener('scroll', handleWindowScroll, true)
}

function toggleOpen() {
  if (isOpen.value) {
    closeDropdown()
  } else {
    openDropdown()
  }
}

function handleOutsideClick(e: MouseEvent) {
  const target = e.target as Node | null
  if (!target) return
  if (triggerWrapRef.value?.contains(target)) return
  if (dropdownRef.value?.contains(target)) return
  closeDropdown()
}

function handleWindowScroll(e: Event) {
  const target = e.target as Node | null
  if (target && dropdownRef.value?.contains(target)) return
  updatePosition()
}

function clearSearch() {
  searchQuery.value = ''
  nextTick(() => {
    searchInputRef.value?.focus()
  })
}

function moveActive(delta: number) {
  const len = filteredOptions.value.length
  if (!len) return
  activeIndex.value = (activeIndex.value + delta + len) % len
  scrollOptionIntoView(activeIndex.value)
}

function selectActive() {
  const opt = filteredOptions.value[activeIndex.value]
  if (opt) {
    selectOption(opt.value)
  }
}

function selectOption(val: string) {
  const changed = val !== props.modelValue
  closeDropdown()
  if (changed) {
    emit('update:modelValue', val)
    emit('change', val)
  }
}

watch(searchQuery, () => {
  optionRefs.value = {}
  activeIndex.value = 0
  if (listRef.value) {
    listRef.value.scrollTop = 0
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', handleOutsideClick, true)
  window.removeEventListener('resize', updatePosition)
  window.removeEventListener('scroll', handleWindowScroll, true)
})
</script>

<style scoped>
.searchable-param-select {
  display: inline-block;
  position: relative;
}

.sps-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 4px 8px;
  border: 1px solid #d9d9d9;
  border-radius: 4px;
  background: #ffffff;
  color: #1f2937;
  font-size: 12px;
  line-height: 1.4;
  min-width: 180px;
  max-width: 300px;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.sps-trigger:hover {
  border-color: #93c5fd;
}

.sps-trigger.open {
  border-color: #1890ff;
  box-shadow: 0 0 0 2px rgba(24, 144, 255, 0.15);
}

.sps-trigger-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.sps-arrow {
  flex-shrink: 0;
  font-size: 10px;
  color: #6b7280;
}
</style>

<style>
.sps-dropdown {
  z-index: 9999;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.16);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.sps-search-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border-bottom: 1px solid #e5e7eb;
  background: #f8fafc;
  flex-shrink: 0;
}

.sps-search-icon {
  font-size: 12px;
  color: #64748b;
  flex-shrink: 0;
}

.sps-search-input {
  flex: 1;
  min-width: 0;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  padding: 4px 8px;
  font-size: 12px;
  color: #111827;
  background: #ffffff;
  outline: none;
}

.sps-search-input:focus {
  border-color: #1890ff;
  box-shadow: 0 0 0 2px rgba(24, 144, 255, 0.12);
}

.sps-clear-btn {
  border: none;
  background: #e2e8f0;
  color: #475569;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex-shrink: 0;
}

.sps-clear-btn:hover {
  background: #cbd5e1;
  color: #0f172a;
}

.sps-count {
  font-size: 11px;
  color: #64748b;
  white-space: nowrap;
  flex-shrink: 0;
}

.sps-list {
  max-height: var(--sps-list-max-h, 320px);
  overflow-y: auto;
  padding: 4px 0;
}

.sps-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  font-size: 12px;
  color: #1f2937;
  cursor: pointer;
  user-select: none;
}

.sps-option.active {
  background: #eff6ff;
  color: #1d4ed8;
}

.sps-option.selected {
  background: #e6f7ff;
  color: #1890ff;
  font-weight: 600;
}

.sps-option.selected.active {
  background: #dbeafe;
}

.sps-option-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.sps-check {
  flex-shrink: 0;
  font-size: 12px;
  color: #1890ff;
}

.sps-empty {
  padding: 16px 12px;
  text-align: center;
  font-size: 12px;
  color: #94a3b8;
}
</style>
