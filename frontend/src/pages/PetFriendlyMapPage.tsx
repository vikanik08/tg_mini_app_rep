import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useSearchParams } from "react-router-dom";
import { ArrowUpRight, ChevronDown, Coffee, Hotel, MapPin, PawPrint, Search, Trees, X } from "lucide-react";
import { useAdminMe } from "@/entities/admin/useAdminMe";
import { api } from "@/shared/api/client";
import { readCurrentUser } from "@/shared/lib/subscription";
import AppLayout from "@/widgets/layout/AppLayout";
import "./pet-friendly-map-page.css";

const cities = {
  moscow: { label: "Москва", center: "37.6176,55.7558" },
  petersburg: { label: "Санкт-Петербург", center: "30.3159,59.9398" },
} as const;
type City = keyof typeof cities;
type Place = { id: number; name: string; category: string; address: string; description: string; source: string };
type MapPreview = Record<City, Place[]> & { maps: Record<City, string | null> };
type Filter = keyof typeof groups | "all";

const groups = {
  food: { label: "Еда и кофе", icon: Coffee, match: /кафе|ресторан|бар(ы|ы и)|пекарн/i },
  outdoors: { label: "Прогулки", icon: Trees, match: /парк|площадк|отдых/i },
  stays: { label: "Отели", icon: Hotel, match: /^отели/i },
  services: { label: "Магазины и услуги", icon: PawPrint, match: /./ },
} as const;

const filters = Object.keys(groups) as Array<keyof typeof groups>;
const pageSize = 15;

function placeGroup(place: Place) {
  return filters.find((key) => groups[key].match.test(place.category)) ?? "services";
}

function normalize(value: string) {
  return value.toLocaleLowerCase("ru").replaceAll("ё", "е").trim();
}

function yandexSearch(query: string) {
  return `https://yandex.ru/maps/?${new URLSearchParams({ text: query })}`;
}

function mapSources(city: City, id: unknown) {
  if (typeof id === "string" && /^[a-f0-9]{64}$/i.test(id)) {
    const um = `constructor:${id}`;
    return {
      embed: `https://yandex.ru/map-widget/v1/?${new URLSearchParams({ um, source: "constructor" })}`,
      external: `https://yandex.ru/maps/?${new URLSearchParams({ um, source: "constructorLink" })}`,
    };
  }
  return {
    embed: `https://yandex.ru/map-widget/v1/?${new URLSearchParams({ ll: cities[city].center, z: "11", l: "map" })}`,
    external: yandexSearch(cities[city].label),
  };
}

async function fetchMapPreview(signal: AbortSignal) {
  const response = await api.get<MapPreview>("/admin/pet-friendly", { signal });
  return response.data;
}

function CityMap({ city }: { city: City }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(pageSize);
  const catalog = useQuery({
    queryKey: ["pet-friendly-preview", readCurrentUser()?.id],
    queryFn: ({ signal }) => fetchMapPreview(signal),
    retry: false,
    staleTime: 5 * 60_000,
  });
  const map = mapSources(city, catalog.data?.maps?.[city]);
  const cityPlaces = catalog.data?.[city];
  const places = (cityPlaces ?? []).filter((place) =>
    (filter === "all" || placeGroup(place) === filter)
    && normalize(`${place.name} ${place.address} ${place.category}`).includes(normalize(search)),
  );

  function selectFilter(value: Filter) {
    setFilter(value);
    setLimit(pageSize);
  }

  function updateSearch(value: string) {
    setSearch(value);
    setLimit(pageSize);
  }

  return (
    <>
      <div className="P-PetMap__map">
        <iframe
          key={map.embed}
          src={map.embed}
          title={`Яндекс Карта: ${cities[city].label}`}
          referrerPolicy="strict-origin-when-cross-origin"
          allowFullScreen
        />
      </div>
      <a className="P-PetMap__mapLink" href={map.external} target="_blank" rel="noopener noreferrer">
        Открыть в Яндекс Картах <ArrowUpRight size={16} aria-hidden="true" />
      </a>

      <section className="P-PetMap__catalog" aria-labelledby="places-title">
        <div className="P-PetMap__listTitle">
          <h2 id="places-title">Места</h2>
          {cityPlaces && <output aria-label="Найдено мест">{places.length} из {cityPlaces.length}</output>}
        </div>
        <div className="P-PetMap__search">
          <Search size={18} aria-hidden="true" />
          <input type="search" aria-label="Поиск мест" placeholder="Название или адрес" value={search} onChange={(event) => updateSearch(event.target.value)} />
          {search && <button type="button" aria-label="Очистить поиск" onClick={() => updateSearch("")}><X size={18} /></button>}
        </div>
        <div className="P-PetMap__filters" role="group" aria-label="Категории мест">
          <button type="button" aria-pressed={filter === "all"} onClick={() => selectFilter("all")}>Все</button>
          {filters.map((key) => {
            const group = groups[key];
            return <button type="button" key={key} aria-pressed={filter === key} onClick={() => selectFilter(key)}><group.icon size={15} aria-hidden="true" />{group.label}</button>;
          })}
        </div>
        {catalog.isPending ? <p role="status">Загружаем места…</p> : catalog.isError ? (
          <div role="status">
            <p>Не удалось загрузить список.</p>
            <button className="P-PetMap__more" type="button" onClick={() => void catalog.refetch()}>Повторить</button>
          </div>
        ) : !places.length ? <p role="status">Ничего не найдено.</p> : (
          <ul className="P-PetMap__list">
            {places.slice(0, limit).map((place) => {
              const Icon = groups[placeGroup(place)].icon;
              const hasAddress = place.address !== cities[city].label && !/только онлайн/i.test(place.address);
              const mapQuery = [cities[city].label, place.name, hasAddress ? place.address : ""].filter(Boolean).join(", ");
              return (
                <li key={place.id}>
                  <details name={`places-${city}`}>
                    <summary>
                      <span className="P-PetMap__placeIcon"><Icon size={19} aria-hidden="true" /></span>
                      <span className="P-PetMap__placeText"><strong>{place.name}</strong><small>{place.address}</small></span>
                      <ChevronDown className="P-PetMap__chevron" size={17} aria-hidden="true" />
                    </summary>
                    <div className="P-PetMap__details">
                      <small>{place.category}</small>
                      {place.description && <p>{place.description}</p>}
                      <div className="P-PetMap__links">
                        {!/только онлайн/i.test(place.address) && <a href={yandexSearch(mapQuery)} target="_blank" rel="noopener noreferrer"><MapPin size={16} aria-hidden="true" /> На карте</a>}
                        {place.source && <a href={place.source} target="_blank" rel="noopener noreferrer">Источник <ArrowUpRight size={15} aria-hidden="true" /></a>}
                      </div>
                    </div>
                  </details>
                </li>
              );
            })}
          </ul>
        )}
        {places.length > limit && <button type="button" className="P-PetMap__more" onClick={() => setLimit((current) => current + pageSize)}>Показать ещё</button>}
      </section>
    </>
  );
}

export default function PetFriendlyMapPage() {
  const [params, setParams] = useSearchParams();
  const admin = useAdminMe();
  const city: City = params.get("city") === "petersburg" ? "petersburg" : "moscow";
  if (admin.isLoading) return <AppLayout><p role="status">Загрузка…</p></AppLayout>;
  if (admin.isError || admin.data?.is_admin !== true) return <Navigate to="/" replace />;

  return (
    <AppLayout>
      <div className="P-PetMap">
        <h1>Пет-френдли карта</h1>
        <div className="P-PetMap__cities" role="group" aria-label="Город">
          {(Object.keys(cities) as City[]).map((key) => (
            <button key={key} type="button" aria-pressed={city === key} onClick={() => setParams((current) => {
              const next = new URLSearchParams(current);
              if (key === "moscow") next.delete("city");
              else next.set("city", key);
              return next;
            })}>{cities[key].label}</button>
          ))}
        </div>
        <CityMap key={city} city={city} />
      </div>
    </AppLayout>
  );
}
