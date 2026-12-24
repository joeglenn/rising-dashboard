// Copyright 2026 Joe Glenn
// Runs before the first paint so the page never flashes the other machine's theme
document.documentElement.dataset.machine = localStorage.getItem('machine') === 'cuda' ? 'cuda' : 'halo';
