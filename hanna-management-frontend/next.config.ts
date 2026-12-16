import type { NextConfig } from 'next';

/**
 * Product images come from the Django backend's media host. Every host that
 * may serve them must be listed for next/image to optimise them (resize per
 * device, AVIF/WebP). Set NEXT_IMAGE_UNOPTIMIZED=1 to bypass the optimiser
 * (e.g. if the server can't reach the media host).
 */
function hostOf(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname;
  } catch {
    return null;
  }
}

const imageHosts = Array.from(
  new Set(
    [
      'backend.hanna.co.zw',
      hostOf(process.env.NEXT_PUBLIC_API_URL),
      hostOf(process.env.NEXT_PUBLIC_MEDIA_URL),
      ...(process.env.NEXT_IMAGE_HOSTS || '').split(',').map((h) => h.trim()),
    ].filter((h): h is string => Boolean(h)),
  ),
);

const nextConfig: NextConfig = {
  images: {
    unoptimized: process.env.NEXT_IMAGE_UNOPTIMIZED === '1',
    formats: ['image/avif', 'image/webp'],
    remotePatterns: imageHosts.flatMap((hostname) => [
      { protocol: 'https' as const, hostname, pathname: '/media/**' },
      { protocol: 'http' as const, hostname, pathname: '/media/**' },
    ]),
    deviceSizes: [360, 414, 640, 768, 1024, 1280, 1536],
    imageSizes: [64, 96, 128, 160, 200, 256, 320],
    minimumCacheTTL: 60 * 60 * 24,
  },
};

export default nextConfig;
