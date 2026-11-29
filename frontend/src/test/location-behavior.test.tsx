import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { I18nProvider } from '@/lib/orca/i18n';
const mocks = vi.hoisted(() => ({ setLocation: vi.fn(), navigate: vi.fn() }));
vi.mock('react-router-dom', () => ({ useNavigate: () => mocks.navigate, useLocation: () => ({ state: null }) }));
vi.mock('@/components/orca/AppShell', () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock('@/components/SEO', () => ({ SEO: () => null }));
vi.mock('@/components/orca/MapPanel', () => ({ MapPanel: ({ onSelect, hasSelection }: any) => <button data-selected={hasSelection} onClick={() => onSelect({ lat: 20.9, lon: 70.3 })}>Select coastal test point</button> }));
vi.mock('@/lib/orca/session', () => ({ useSession: () => ({ location: null, setLocation: mocks.setLocation }) }));
vi.mock('@/services/api', () => ({ saveSelectedLocation: vi.fn() }));
vi.mock('@/lib/orca/geo', () => ({ classifyLocation: (c: any) => ({ area: c.lat > 25 ? 'inland' : 'coastal', distanceToCoastKm: 1 }), reverseLabel: vi.fn().mockResolvedValue(null), formatCoords: (c: any) => `${c.lat}, ${c.lon}`, nearestCoastPoint: () => ({lat:20.9,lon:70.3}), searchIndianPlaces: vi.fn().mockResolvedValue([]) }));
import { saveSelectedLocation } from '@/services/api';
import { searchIndianPlaces } from '@/lib/orca/geo';
import LocationPage from '@/pages/LocationPage';
const mount = () => render(<I18nProvider><LocationPage /></I18nProvider>);
const gps = (handler: any) => Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: handler } });
beforeEach(() => { vi.mocked(saveSelectedLocation).mockResolvedValue({ is_coastal_supported: true }); });
it('does not treat the map center as a selected user location', () => {
  mount(); expect(screen.getByRole('button', {name:'Confirm this location'})).toBeDisabled();
  expect(screen.getByText('No location selected yet')).toBeVisible();
  expect(screen.getByText('Select coastal test point')).toHaveAttribute('data-selected', 'false');
  expect(mocks.setLocation).not.toHaveBeenCalled();
});

afterEach(() => vi.useRealTimers());
it('suggests places after a debounce without Search and supports keyboard selection', async () => {
  vi.useFakeTimers();
  vi.mocked(searchIndianPlaces).mockResolvedValue([{name:'Veraval',admin:'Gujarat',coords:{lat:20.9,lon:70.3}}]);
  mount();
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'Vera'}});
  expect(searchIndianPlaces).not.toHaveBeenCalled();
  await act(async () => vi.advanceTimersByTime(350));
  expect(searchIndianPlaces).toHaveBeenCalledWith('Vera', expect.any(AbortSignal));
  expect(screen.getByRole('option')).toHaveTextContent('Veraval');
  expect(screen.getByRole('listbox').compareDocumentPosition(screen.getByLabelText('Latitude')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByRole('button', {name:'Confirm this location'})).toBeDisabled();
  fireEvent.keyDown(screen.getByRole('combobox'), {key:'ArrowDown'});
  fireEvent.keyDown(screen.getByRole('combobox'), {key:'Enter'});
  expect(screen.queryByRole('listbox')).toBeNull();
  expect(screen.getByRole('button', {name:'Confirm this location'})).toBeEnabled();
  expect(screen.getByText('Select coastal test point')).toHaveAttribute('data-selected', 'true');
});
it('ignores stale results, cancels on clearing and unmount, and hides on Escape', async () => {
  vi.useFakeTimers();
  let resolveOld: (places: any[]) => void = () => {};
  vi.mocked(searchIndianPlaces).mockImplementationOnce(() => new Promise(resolve => {resolveOld = resolve;})).mockResolvedValue([]);
  const view = mount();
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'Old'}});
  await act(async () => vi.advanceTimersByTime(350));
  const signal = vi.mocked(searchIndianPlaces).mock.calls[0]![1]!;
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'New'}});
  expect(signal.aborted).toBe(true);
  await act(async () => { resolveOld([{name:'Stale',coords:{lat:1,lon:2}}]); });
  expect(screen.queryByText('Stale')).toBeNull();
  await act(async () => vi.advanceTimersByTime(350));
  expect(screen.getByText(/No places found/)).toBeVisible();
  fireEvent.keyDown(screen.getByRole('combobox'), {key:'Escape'});
  expect(screen.queryByText(/No places found/)).toBeNull();
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'Ve'}});
  await act(async () => vi.advanceTimersByTime(350));
  expect(searchIndianPlaces).toHaveBeenCalledTimes(2);
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'Veraval'}});
  view.unmount();
  await act(async () => vi.advanceTimersByTime(350));
  expect(searchIndianPlaces).toHaveBeenCalledTimes(2);
});
it('shows a search error without selecting a fake location and can retry', async () => {
  vi.useFakeTimers();
  vi.mocked(searchIndianPlaces).mockRejectedValueOnce(new Error('offline')).mockResolvedValue([]);
  mount(); fireEvent.change(screen.getByRole('combobox'), {target:{value:'Veraval'}});
  await act(async () => vi.advanceTimersByTime(350));
  expect(screen.getByRole('button', {name:'Confirm this location'})).toBeDisabled();
  fireEvent.submit(screen.getByRole('combobox').closest('form')!);
  await act(async () => vi.advanceTimersByTime(350));
  expect(searchIndianPlaces).toHaveBeenCalledTimes(2);
  expect(screen.getByText(/No places found/)).toBeVisible();
});
it('permission denial allows explicit manual selection and persists before navigation', async () => {
  gps((_success: any, failure: any) => failure({code:1})); mount();
  fireEvent.click(screen.getByRole('button',{name:'Allow GPS location'}));
  expect(screen.getByText(/Location permission was denied/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'Select coastal test point'}));
  fireEvent.click(screen.getByRole('button',{name:'Confirm this location'}));
  await waitFor(() => expect(mocks.navigate).toHaveBeenCalledWith('/dashboard', {replace:true}));
  expect(saveSelectedLocation).toHaveBeenCalledWith(20.9,70.3,undefined);
  expect(mocks.setLocation).toHaveBeenCalledWith(expect.objectContaining({source:'manual'}));
});
it('GPS success uses measured coordinates and accuracy', async () => {
  gps((success: any) => success({coords:{latitude:20.9,longitude:70.3,accuracy:15}})); mount();
  fireEvent.click(screen.getByRole('button',{name:'Allow GPS location'}));
  fireEvent.click(screen.getByRole('button',{name:'Confirm this location'}));
  await waitFor(() => expect(saveSelectedLocation).toHaveBeenCalledWith(20.9,70.3,15));
  expect(mocks.setLocation).toHaveBeenCalledWith(expect.objectContaining({source:'gps'}));
});
it('server-rejected inland GPS location cannot become the selected location', async () => {
  vi.mocked(saveSelectedLocation).mockResolvedValue({is_coastal_supported:false});
  gps((success: any) => success({coords:{latitude:28.6,longitude:77.2,accuracy:10}})); mount();
  fireEvent.click(screen.getByRole('button',{name:'Allow GPS location'}));
  fireEvent.click(screen.getByRole('button',{name:'Confirm this location'}));
  await waitFor(() => expect(saveSelectedLocation).toHaveBeenCalled());
  expect(mocks.setLocation).not.toHaveBeenCalled();
  expect(mocks.navigate).not.toHaveBeenCalled();
});
it('storage failure leaves the selected point available without false persistence', async () => {
  vi.mocked(saveSelectedLocation).mockRejectedValue(new Error('unavailable')); mount();
  fireEvent.click(screen.getByRole('button',{name:'Select coastal test point'}));
  fireEvent.click(screen.getByRole('button',{name:'Confirm this location'}));
  await waitFor(() => expect(screen.getByRole('button',{name:'Confirm this location'})).toBeEnabled());
  expect(mocks.setLocation).not.toHaveBeenCalled(); expect(mocks.navigate).not.toHaveBeenCalled();
});

it('has no demonstration port/weather presets and accepts island coordinates for server validation', async () => {
  mount();
  expect(screen.queryByText(/Major Indian Coastal Ports/)).toBeNull();
  fireEvent.change(screen.getByLabelText('Latitude'), {target:{value:'7'}});
  fireEvent.change(screen.getByLabelText('Longitude'), {target:{value:'93.6'}});
  fireEvent.submit(screen.getByLabelText('Latitude').closest('form')!);
  fireEvent.click(screen.getByRole('button',{name:'Confirm this location'}));
  await waitFor(() => expect(saveSelectedLocation).toHaveBeenCalledWith(7,93.6,undefined));
});

it('selects Mumbai on click/tap without pressing Search even when input blurs with null relatedTarget (iOS/Android/Safari)', async () => {
  vi.useFakeTimers();
  vi.mocked(searchIndianPlaces).mockResolvedValueOnce([
    { name: 'Mumbai', admin: 'Maharashtra', coords: { lat: 19.076, lon: 72.8777 } },
    { name: 'Mumbra', admin: 'Maharashtra', coords: { lat: 19.175, lon: 73.022 } },
  ]);
  mount();
  const input = screen.getByRole('combobox');
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: 'MUM' } });
  await act(async () => vi.advanceTimersByTime(350));

  const mumbaiBtn = screen.getByRole('button', { name: /Mumbai/i });
  // Simulate mobile touch / Safari click: mousedown -> input blur (relatedTarget: null) -> click
  fireEvent.mouseDown(mumbaiBtn);
  fireEvent.blur(input, { relatedTarget: null });
  expect(screen.getByRole('listbox')).toBeVisible();
  fireEvent.click(mumbaiBtn);

  expect(screen.queryByRole('listbox')).toBeNull();
  expect(input).toHaveValue('Mumbai, Maharashtra');
  expect(screen.getByText('Mumbai, Maharashtra')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Confirm this location' })).toBeEnabled();
  expect(screen.getByText('Select coastal test point')).toHaveAttribute('data-selected', 'true');
});

it('closes suggestions on outside pointerdown', async () => {
  vi.useFakeTimers();
  vi.mocked(searchIndianPlaces).mockResolvedValueOnce([
    { name: 'Mumbai', admin: 'Maharashtra', coords: { lat: 19.076, lon: 72.8777 } },
  ]);
  mount();
  fireEvent.change(screen.getByRole('combobox'), { target: { value: 'MUM' } });
  await act(async () => vi.advanceTimersByTime(350));
  expect(screen.getByRole('listbox')).toBeVisible();
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole('listbox')).toBeNull();
});
