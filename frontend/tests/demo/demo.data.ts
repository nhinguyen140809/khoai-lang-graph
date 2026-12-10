import path from 'node:path'

/** The case of the demonstration: one idea in Vietnamese, with one note of a university advisor. */
export const idea = 'Tai xay nen tang giup sinh vien dai hoc tim co van nghe nghiep.'

export const projectName = 'Career mentoring platform'

export const note = {
  title: 'Ghi nho co van DH Bach Khoa',
  name: 'mentoring-notes.md',
  text: `# Ghi nho co van — Truong DH Bach Khoa

## Phu huynh bao cao
70% cau hoi mentoring lap lai hang tuan. Muon danh sach FAQ tim duoc.

## Sinh vien can
- Tim co van theo nganh nghe va gio ranh
- Book lich nhanh trong vai cu bam

## Co van muon
- Loc yeu cau truoc khi nhan
- Lich ro rang, khong trung
`,
}

/** The results are in English, the default language of a project. */
export const runConfig = {
  max_cost_usd: 6,
  parameters: { target_sources_num: 3, target_personas_num: 5, max_turns: 8, max_iterations: 2 },
}

/** The account of the demonstration, made on its own database the first time. */
export const account = {
  email: 'demo@example.com',
  password: 'demo-password',
  display_name: 'Demo User',
}

export const demoDatabase = path.join(import.meta.dirname, '../../../backend/data/demo.db')

/** Where the screenshots and the ids of the run go; git-ignored. */
export const demoOutput = path.join(import.meta.dirname, '../../screenshots/demo')

export const runFile = path.join(demoOutput, 'run.json')

export const storageState = path.join(import.meta.dirname, '../.auth/demo.json')
