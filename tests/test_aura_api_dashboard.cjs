"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
class El{constructor(){this.dataset={};this.textContent="";}}
const status=()=>({api_version:"1",system:"A.U.R.A.",mode:"RESEARCH_ONLY",research_only:true,actionable:false,
gates:{market_data:"UNAVAILABLE",session:"UNAVAILABLE",news:"UNAVAILABLE",execution:"UNAVAILABLE"},
capabilities:{live_market_data:false,continuous_scanning:false,broker_connection:false,notifications:false}});
function setup(fetcher){const nodes={"api-status":new El(),"api-mode":new El()};const document={documentElement:{dataset:{}},getElementById:id=>nodes[id]};
const context={document,fetch:fetcher,Number,Object,String,Error,JSON};vm.runInNewContext(fs.readFileSync("aura-dashboard/app.js","utf8"),context);return{nodes,context};}
test("accepts only safe local API status",async()=>{const{nodes,context}=setup(async()=>({ok:true,json:async()=>status()}));await context.loadApiStatus();assert.equal(nodes["api-status"].dataset.connection,"connected");assert.match(nodes["api-status"].textContent,/all four critical gates UNAVAILABLE/);});
test("remains offline when API is unavailable",async()=>{const{nodes,context}=setup(async()=>{throw Error("offline");});await context.loadApiStatus();assert.equal(nodes["api-status"].dataset.connection,"offline");assert.equal(nodes["api-mode"].textContent,"OFFLINE");});
test("rejects unsafe API flags",async()=>{const{nodes,context}=setup(async()=>({ok:true,json:async()=>({...status(),actionable:true})}));await context.loadApiStatus();assert.equal(nodes["api-status"].dataset.connection,"offline");});
