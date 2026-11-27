import { defineConfig } from '@playwright/test'
export default defineConfig({testDir:'./e2e',timeout:180000,workers:1,use:{baseURL:'http://127.0.0.1:18084',
  browserName:'chromium',channel:'msedge',headless:true,viewport:{width:1440,height:960},trace:'retain-on-failure'},
  reporter:[['list']]})
