'use client';

import Link from 'next/link';
import { FiSun, FiWifi, FiPackage, FiMonitor, FiMessageCircle, FiChevronRight, FiSmartphone } from 'react-icons/fi';
import { TbFridge } from 'react-icons/tb';

interface HeroBannerProps {
  whatsappNumber: string;
  onShopNow: () => void;
}

export default function HeroBanner({ whatsappNumber, onShopNow }: HeroBannerProps) {
  const waLink = whatsappNumber
    ? `https://wa.me/${whatsappNumber}?text=${encodeURIComponent('Hi, I would like a quote — I am interested in your products.')}`
    : null;

  return (
    <section className="relative overflow-hidden bg-white rounded-2xl border border-purple-100 shadow-sm mb-8">
      {/* Background decoration */}
      <div className="absolute inset-0 pointer-events-none overflow-hidden">
        <div className="absolute -top-16 -right-16 w-64 h-64 rounded-full bg-orange-100 opacity-50" />
        <div className="absolute bottom-0 left-0 w-48 h-48 rounded-full bg-sky-100 opacity-60" />
        <div className="absolute top-1/2 right-1/4 w-32 h-32 rounded-full bg-purple-100 opacity-40" />
      </div>

      <div className="relative max-w-7xl mx-auto px-6 sm:px-10 py-10 sm:py-14 flex flex-col md:flex-row items-center gap-8">
        {/* Text */}
        <div className="flex-1 text-center md:text-left">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-orange-50 border border-orange-200 text-orange-600 text-xs font-semibold mb-4">
            <FiSun className="w-3.5 h-3.5" />
            Zimbabwe's Premium Shop
          </div>
          <h1 className="text-3xl sm:text-4xl lg:text-5xl font-extrabold text-purple-900 leading-tight mb-3">
            Solar, Appliances, Phones &amp; More —<br className="hidden sm:block" />
            <span className="text-orange-500">Delivered to Your Door</span>
          </h1>
          <p className="text-gray-600 text-base sm:text-lg max-w-lg mx-auto md:mx-0 mb-6">
            Solar systems, home appliances, smartphones, Starlink and furniture. Trusted by thousands across Zimbabwe.
          </p>

          <div className="flex flex-col sm:flex-row gap-3 justify-center md:justify-start">
            <button
              onClick={onShopNow}
              className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-orange-500 hover:bg-orange-600 text-white font-bold rounded-xl shadow-md transition text-sm"
            >
              Shop Now
              <FiChevronRight className="w-4 h-4" />
            </button>
            {waLink ? (
              <a
                href={waLink}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-sky-50 hover:bg-sky-100 text-sky-700 border border-sky-300 font-semibold rounded-xl transition text-sm"
              >
                <FiMessageCircle className="w-4 h-4" />
                Free Quote on WhatsApp
              </a>
            ) : (
              <span className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-sky-50 text-sky-400 border border-sky-200 font-semibold rounded-xl text-sm cursor-default">
                <FiMessageCircle className="w-4 h-4" />
                WhatsApp Support
              </span>
            )}
          </div>
        </div>

        {/* Icon collage */}
        <div className="hidden md:grid grid-cols-3 gap-3 flex-shrink-0">
          {[
            { icon: <FiSun className="w-7 h-7 text-orange-500" />, label: 'Solar', href: '/shop/solar', bg: 'bg-orange-50 border-orange-200' },
            { icon: <TbFridge className="w-7 h-7 text-cyan-600" />, label: 'Appliances', href: '/shop/appliances', bg: 'bg-cyan-50 border-cyan-200' },
            { icon: <FiSmartphone className="w-7 h-7 text-indigo-500" />, label: 'Phones', href: '/shop/phones', bg: 'bg-indigo-50 border-indigo-200' },
            { icon: <FiWifi className="w-7 h-7 text-sky-500" />, label: 'Starlink', href: '/shop/starlink', bg: 'bg-sky-50 border-sky-200' },
            { icon: <FiPackage className="w-7 h-7 text-purple-500" />, label: 'Furniture', href: '/shop/furniture', bg: 'bg-purple-50 border-purple-200' },
            { icon: <FiMonitor className="w-7 h-7 text-green-600" />, label: 'Tech', href: '/shop/tech', bg: 'bg-green-50 border-green-200' },
          ].map(({ icon, label, href, bg }) => (
            <Link key={label} href={href} className={`flex flex-col items-center gap-2 p-4 rounded-2xl border ${bg} w-24 hover:shadow-md transition`}>
              {icon}
              <span className="text-xs font-semibold text-gray-700 text-center">{label}</span>
            </Link>
          ))}
        </div>
      </div>

      {/* Trust strip */}
      <div className="relative bg-purple-50 border-t border-purple-100 px-6 py-3">
        <div className="max-w-7xl mx-auto flex flex-wrap justify-center md:justify-start gap-4 text-xs font-semibold text-purple-700">
          {['✓ PayNow Accepted', '✓ Free Quote', '✓ WhatsApp Support', '✓ Warranty Included', '✓ Nationwide Delivery'].map((b) => (
            <span key={b} className="bg-white px-3 py-1 rounded-full border border-purple-200">{b}</span>
          ))}
        </div>
      </div>
    </section>
  );
}
