export class Counter { async fetch() {return new Response('fixture')} }
export default {fetch(request,env){return new Response(env.COLOR)}};
