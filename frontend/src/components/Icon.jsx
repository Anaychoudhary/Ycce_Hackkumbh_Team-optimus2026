const iconPaths = {
  layers: (
    <>
      <path d="m12 3 8 4.5-8 4.5-8-4.5L12 3Z" />
      <path d="m4 12 8 4.5 8-4.5M4 16.5l8 4.5 8-4.5" />
      <circle cx="12" cy="7.5" r="1" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3 19 6v5c0 4.7-2.9 8.1-7 10-4.1-1.9-7-5.3-7-10V6l7-3Z" />
      <path d="m8.5 12 2.2 2.2 4.8-4.8" />
    </>
  ),
  retry: (
    <>
      <path d="M20 7v5h-5M4 17v-5h5" />
      <path d="M6.1 9a7 7 0 0 1 11.6-2L20 12M4 12l2.3 5a7 7 0 0 0 11.6-2" />
    </>
  ),
  diagnostics: (
    <>
      <path d="M4 19V5m0 14h16" />
      <path d="m7 15 3-4 3 2 5-6" />
      <circle cx="7" cy="15" r="1" />
      <circle cx="10" cy="11" r="1" />
      <circle cx="13" cy="13" r="1" />
      <circle cx="18" cy="7" r="1" />
    </>
  ),
  pulse: (
    <>
      <path d="M3 12h4l2.2-6 4.1 12 2.2-6H21" />
      <circle cx="12" cy="12" r="9" />
    </>
  ),
  unstable: (
    <>
      <path d="m12 3 9 16H3L12 3Z" />
      <path d="M12 9v4m0 3h.01" />
      <path d="M7 21h10" />
    </>
  ),
  support: (
    <>
      <path d="M5 4h14M7 4v3l3 2v9l-3 2v2m10-18v3l-3 2v9l3 2v2M5 22h14" />
      <path d="M10 12h4" />
    </>
  ),
  route: (
    <>
      <path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" />
      <circle cx="12" cy="10" r="2" />
      <path d="M3 4v3m0 0h3m-3 0 3-3" />
    </>
  ),
  reset: (
    <>
      <path d="M4 11a8 8 0 1 1 1.6 5.2" />
      <path d="M4 5v6h6" />
      <path d="M12 8v4l2.5 1.5" />
    </>
  ),
  close: (
    <>
      <path d="m6 6 12 12M18 6 6 18" />
    </>
  ),
  check: (
    <>
      <path d="m5 12 4 4L19 6" />
    </>
  ),
}

export default function Icon({ name, size = 18, className = '' }) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {iconPaths[name] ?? iconPaths.layers}
    </svg>
  )
}
