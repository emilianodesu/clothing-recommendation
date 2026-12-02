import { useEffect } from 'react';
import { BrowserRouter, HashRouter, Route, Routes, useLocation } from 'react-router-dom';
import { IS_STATIC_DEMO } from './api';
import { DetailDrawer } from './components/DetailDrawer';
import { Footer } from './components/Footer';
import { Navbar } from './components/Navbar';
import { ShopperProvider, useShopper } from './context/ShopperContext';
import { Home } from './pages/Home';
import { Mapa } from './pages/Mapa';
import { Modelo } from './pages/Modelo';
import { ParaTi } from './pages/ParaTi';
import { Perfiles } from './pages/Perfiles';
import { Tienda } from './pages/Tienda';

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

function Shell() {
  const { pathname } = useLocation();
  const { toast } = useShopper();
  const isFullViewportMap = pathname.startsWith('/mapa');

  return (
    <>
      <ScrollToTop />
      <Navbar />
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/para-ti" element={<ParaTi />} />
          <Route path="/perfiles" element={<Perfiles />} />
          <Route path="/tienda" element={<Tienda />} />
          <Route path="/mapa" element={<Mapa />} />
          <Route path="/modelo" element={<Modelo />} />
          <Route path="*" element={<Home />} />
        </Routes>
      </main>
      {!isFullViewportMap && <Footer />}
      <DetailDrawer />
      {toast && (
        <div className="toast" role="status" aria-live="polite">
          <span>✦</span>
          <span>{toast}</span>
        </div>
      )}
    </>
  );
}

export default function App() {
  if (IS_STATIC_DEMO) {
    return (
      <HashRouter>
        <ShopperProvider>
          <Shell />
        </ShopperProvider>
      </HashRouter>
    );
  }
  const basename = (import.meta.env.BASE_URL || '/').replace(/\/+$/, '') || '/';
  return (
    <BrowserRouter basename={basename}>
      <ShopperProvider>
        <Shell />
      </ShopperProvider>
    </BrowserRouter>
  );
}
