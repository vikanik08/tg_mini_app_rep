import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
export default defineConfig({root:path.resolve('neuro-client'),base:'/neuroshpargalka/',plugins:[react()],resolve:{alias:{react:path.resolve('node_modules/react'),'react-dom':path.resolve('node_modules/react-dom')}},build:{outDir:path.resolve('../backend/app/neuroshpargalka/static'),emptyOutDir:true}});
