import React from 'react';
import {createRoot} from 'react-dom/client';
import Media from './components/Media';
import './style.css';
const path=location.pathname.slice('/neuroshpargalka'.length).replace(/\/$/,'')||'/';
const view=path.startsWith('/post/')?'post':({'/':'feed','/submit':'submit','/rules':'rules','/editor':'editor'} as Record<string,string>)[path]||'feed';
createRoot(document.getElementById('root')!).render(<Media view={view} id={path.startsWith('/post/')?decodeURIComponent(path.slice(6)):undefined}/>);
