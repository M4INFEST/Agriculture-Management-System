import { useEffect, useState, useRef } from 'react';
import Head from 'next/head';

export default function Dashboard() {
  const [logs, setLogs] = useState<any[]>([]);
  const [systemStatus, setSystemStatus] = useState('Connecting to Edge Gateway...');
  const [latestAnomaly, setLatestAnomaly] = useState<any>(null);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    // Connect React directly to the Local Edge Node
    const ws = new WebSocket('ws://localhost:8000/stream');
    wsRef.current = ws;

    ws.onopen = () => setSystemStatus('Live: Connected to FieldOS Edge AI 🟢');
    
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      
      // If it's the Heavy Cloud processing result (GNN + Decision Engine)
      if (data.disease && data.recommendation) {
        setLatestAnomaly(data);
        setLogs(prev => [data, ...prev].slice(0, 50)); // Keep last 50 alerts
      }
    };

    ws.onclose = () => setSystemStatus('Disconnected 🔴');

    return () => ws.close();
  }, []);

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100 font-sans p-8">
      <Head>
        <title>FieldOS Ultra - Live Edge Dashboard</title>
      </Head>

      <header className="mb-8 flex justify-between items-center border-b border-slate-700 pb-4">
        <div>
          <h1 className="text-3xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-emerald-400 to-cyan-500">
            FieldOS Ultra
          </h1>
          <p className="text-slate-400">Autonomous Crop Intelligence Platform</p>
        </div>
        <div className="px-4 py-2 bg-slate-800 rounded-lg shadow-inner">
          <span className="font-mono text-emerald-400">{systemStatus}</span>
        </div>
      </header>

      <main className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        
        {/* Live ESP32 Edge Stream UI Placeholder */}
        <section className="col-span-1 lg:col-span-2 bg-slate-800 p-4 rounded-xl border border-slate-700 shadow-2xl relative">
          <h2 className="text-xl font-semibold mb-4 flex items-center">
            <span className="w-3 h-3 bg-red-500 rounded-full animate-pulse mr-2"></span>
            Live Drone/ESP32 Feed
          </h2>
          <div className="aspect-video bg-black rounded-lg flex items-center justify-center border border-slate-600 relative overflow-hidden">
             
             {/* If we had a live video stream bound, it would render in a <canvas> here */}
             <p className="text-slate-500 font-mono">Stream Awaiting WebRTC Video Connection...</p>
             
             {/* Dynamic Bounding Box Overlay for AI Engine Feedback */}
             {latestAnomaly && (
                 <div className="absolute top-4 right-4 bg-black/70 p-3 rounded text-sm text-yellow-400 font-mono">
                    <p>Alert! {latestAnomaly.disease} Detected</p>
                    <p>Confidence: {(latestAnomaly.confidence * 100).toFixed(1)}%</p>
                 </div>
             )}
          </div>
        </section>

        {/* AI Orchestrator Action Panel */}
        <section className="bg-slate-800 p-6 rounded-xl border border-slate-700 shadow-2xl flex flex-col">
          <h2 className="text-xl font-semibold mb-4 text-cyan-400">GNN Decision Engine</h2>
          
          {latestAnomaly ? (
            <div className="space-y-4">
              <div className="p-4 bg-red-900/30 border border-red-500/50 rounded-lg">
                <h3 className="text-red-400 font-bold uppercase track-wider text-sm mb-1">Critical Anomaly</h3>
                <p className="text-2xl font-bold text-white tracking-wide">{latestAnomaly.disease}</p>
                <div className="flex justify-between text-sm mt-2 text-slate-300">
                  <span>Severity: <span className="text-red-400 font-bold">{latestAnomaly.severity * 100}%</span></span>
                  <span>Risk: <span className="uppercase text-yellow-400 font-bold">{latestAnomaly.risk_level}</span></span>
                </div>
              </div>
              
              <div className="p-4 bg-blue-900/30 border border-blue-500/50 rounded-lg">
                <h3 className="text-blue-400 font-bold uppercase track-wider text-sm mb-1">Cloud Insights</h3>
                <p className="text-sm text-slate-300">Affected Area: {latestAnomaly.affected_area}</p>
                <p className="text-sm text-slate-300">Timeline: {latestAnomaly.prediction}</p>
                <p className="text-sm text-slate-300">Uncertainty (MC Dropout): {latestAnomaly.uncertainty}</p>
              </div>

              <div className="p-4 bg-emerald-900/30 border border-emerald-500/50 rounded-lg flex-grow">
                <h3 className="text-emerald-400 font-bold uppercase track-wider text-sm mb-1">Action Engine</h3>
                <p className="text-lg font-semibold">{latestAnomaly.recommendation}</p>
                <button className="mt-4 w-full py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded font-bold transition">
                   Execute Smart Spray ({latestAnomaly.spray_intensity})
                </button>
              </div>
            </div>
          ) : (
            <div className="flex-grow flex items-center justify-center text-slate-500 text-center px-4">
               Awaiting heavy anomalous frames from Local YOLO Gateway...
            </div>
          )}
        </section>

      </main>
    </div>
  );
}
