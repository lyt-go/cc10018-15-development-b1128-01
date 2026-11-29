import { createRouter, createWebHistory } from 'vue-router'

import ErrataWorkbench from '@/views/ErrataWorkbench.vue'
import NutrientWorkbench from '@/views/NutrientWorkbench.vue'
import Overview from '@/views/Overview.vue'
import PipelineView from '@/views/PipelineView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/pipeline', name: 'pipeline', component: PipelineView },
    // 固定路径必须放在 /:moduleKey 之前
    { path: '/errata-workbench', name: 'errata-workbench', component: ErrataWorkbench },
    { path: '/nutrient-workbench', name: 'nutrient-workbench', component: NutrientWorkbench },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
