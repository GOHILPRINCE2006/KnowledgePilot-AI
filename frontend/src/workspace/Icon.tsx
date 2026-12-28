const paths = {
  departments: 'M9 3h6v5H9zM3 16h6v5H3zm12 0h6v5h-6zM12 8v4M6 16v-4h12v4',
  lock: 'M7 10V7a5 5 0 0 1 10 0v3M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2ZM12 14.5v2',
  eye: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  eyeOff: 'M3 3l18 18M10 5.2a10 10 0 0 1 2-.2c6.5 0 10 7 10 7a19 19 0 0 1-3 4M6 7C3.5 9 2 12 2 12s3.5 7 10 7c1.6 0 3.1-.4 4.4-1M10 10a3 3 0 0 0 4 4',
  shield: 'M12 2 3.5 5.5V11c0 5 4 9 8.5 11 4.5-2 8.5-6 8.5-11V5.5L12 2ZM8.5 12l2.5 2.5 4.5-5',
  documents: 'M14 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8L14 2.5Z M14 2.5V7a1 1 0 0 0 1 1h4.5 M8.5 12.5h7 M8.5 16.5h5',
  members: 'M15 20v-1.5A4.5 4.5 0 0 0 10.5 14h-4A4.5 4.5 0 0 0 2 18.5V20 M12.2 7.4a3.7 3.7 0 1 1-7.4 0 3.7 3.7 0 0 1 7.4 0Z M16 4a3.7 3.7 0 0 1 0 7.1 M17.5 14.2a4.7 4.7 0 0 1 4.5 4.7V20',
  invitations: 'M4.5 4.5h15A2.5 2.5 0 0 1 22 7v10a2.5 2.5 0 0 1-2.5 2.5h-15A2.5 2.5 0 0 1 2 17V7a2.5 2.5 0 0 1 2.5-2.5Z M2.5 6.2l8.3 6a2 2 0 0 0 2.4 0l8.3-6',
  settings: 'M10 2.5h4l.7 2.4 2 .99 2.5-.54 2 3.46-1.7 1.9v2.58l1.7 1.9-2 3.46-2.5-.54-2 .99-.7 2.4h-4l-.7-2.4-2-.99-2.5.54-2-3.46 1.7-1.9v-2.58l-1.7-1.9 2-3.46 2.5.54 2-.99Z M15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 0 1 6.8 0Z',
  building: 'M2 21h20M4 21V4a1.5 1.5 0 0 1 1.5-1.5h8A1.5 1.5 0 0 1 15 4v17m0-12h4a1 1 0 0 1 1 1v11M8 7h3m-3 4h3m-3 4h3m-1.5 6v-2',
  panel: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 4v16',
  menu: 'M3 5h18M3 12h18M3 19h18',
  close: 'M5 5l14 14M19 5 5 19',
  search: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM16 16l5 5',
  user: 'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4.5 20a7.8 6 0 0 1 15 0',
  down: 'm6 9 6 6 6-6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  arrowLeft: 'M20 12H4m6 6-6-6 6-6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3.5 2',
  check: 'M20 6 9 17l-5-5',
  checkCircle: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-13 0 2.5 2.5L16 9',
  xCircle: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-6-3-6 6m0-6 6 6',
  refresh: 'M3 12a9 9 0 0 1 15.3-6.4L21 8m0-5v5h-5m5 4a9 9 0 0 1-15.3 6.4L3 16m0 5v-5h5',
  external: 'M14 5h5v5m0-5-9 9M19 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h4',
  chevronLeft: 'm15 18-6-6 6-6',
  chevronRight: 'm9 18 6-6-6-6',
  inbox: 'M4 13h4l2 3h4l2-3h4M5.5 5h13l2.5 8v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-6l2.5-8Z',
  alert: 'M12 9v4m0 4h.01M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  plus: 'M12 5v14M5 12h14',
  trash: 'M3 6h18M8 6V4h8v2m-9 0 1 14h8l1-14M10 11v5m4-5v5',
  more: 'M12 6h.01M12 12h.01M12 18h.01',
}

export function Icon({ name, size = 20 }: { name: 'overview' | keyof typeof paths; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      {name === 'overview' ? (
        <>
          <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
          <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
          <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
          <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
        </>
      ) : <path d={paths[name]} />}
    </svg>
  )
}
