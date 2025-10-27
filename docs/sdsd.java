                      {/* Modal Crear Producto */}
      {showCreateProductModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b border-gray-200 flex justify-between items-center">
              <h2 className="text-2xl font-bold text-gray-900">Crear Producto</h2>
              <button
                onClick={() => setShowCreateProductModal(false)}
                className="text-gray-400 hover:text-gray-600"
              >
                <X className="w-6 h-6" />
              </button>
            </div>

            <form onSubmit={handleCreateProduct} className="p-6 space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Álbum *
                  </label>
                  <select
                    required
                    value={productFormData.albumId || ''}
                    onChange={(e) => setProductFormData({...productFormData, albumId: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Seleccionar álbum</option>
                    {albums.map((album: any) => (
                      <option key={album.id} value={album.id}>
                        {album.title} - {album.artistName}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Proveedor *
                  </label>
                  <select
                    required
                    value={productFormData.providerId || ''}
                    onChange={(e) => setProductFormData({...productFormData, providerId: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Seleccionar proveedor</option>
                    {allProviders.map((prov: any) => (
                      <option key={prov.id} value={prov.id}>
                        {prov.businessName}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    SKU *
                  </label>
                  <input
                    type="text"
                    required
                    value={productFormData.sku || ''}
                    onChange={(e) => setProductFormData({...productFormData, sku: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Categoría *
                  </label>
                  <select
                    required
                    value={productFormData.categoryId || ''}
                    onChange={(e) => setProductFormData({...productFormData, categoryId: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Seleccionar categoría</option>
                    {categories.map((cat: any) => (
                      <option key={cat.id} value={cat.id}>{cat.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Tipo *
                  </label>
                  <select
                    required
                    value={productFormData.productType || 'PHYSICAL'}
                    onChange={(e) => setProductFormData({...productFormData, productType: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="PHYSICAL">Físico (Vinilo)</option>
                    <option value="DIGITAL">Digital</option>
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Precio *
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    required
                    value={productFormData.price || ''}
                    onChange={(e) => setProductFormData({...productFormData, price: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Stock *
                  </label>
                  <input
                    type="number"
                    required
                    value={productFormData.stockQuantity || 0}
                    onChange={(e) => setProductFormData({...productFormData, stockQuantity: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>

              {productFormData.productType === 'PHYSICAL' && (
                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Condición</label>
                    <select
                      value={productFormData.conditionType || 'NEW'}
                      onChange={(e) => setProductFormData({...productFormData, conditionType: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="NEW">Nuevo</option>
                      <option value="USED_LIKE_NEW">Usado - Como Nuevo</option>
                      <option value="USED_GOOD">Usado - Buen Estado</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Tamaño</label>
                    <select
                      value={productFormData.vinylSize || ''}
                      onChange={(e) => setProductFormData({...productFormData, vinylSize: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="7_INCH">7"</option>
                      <option value="10_INCH">10"</option>
                      <option value="12_INCH">12"</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Velocidad</label>
                    <select
                      value={productFormData.vinylSpeed || ''}
                      onChange={(e) => setProductFormData({...productFormData, vinylSpeed: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="33_RPM">33 RPM</option>
                      <option value="45_RPM">45 RPM</option>
                    </select>
                  </div>
                </div>
              )}

              {productFormData.productType === 'DIGITAL' && (
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Formato</label>
                    <select
                      value={productFormData.fileFormat || ''}
                      onChange={(e) => setProductFormData({...productFormData, fileFormat: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="MP3">MP3</option>
                      <option value="FLAC">FLAC</option>
                      <option value="WAV">WAV</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Tamaño (MB)</label>
                    <input
                      type="number"
                      step="0.1"
                      value={productFormData.fileSizeMB || ''}
                      onChange={(e) => setProductFormData({...productFormData, fileSizeMB: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    />
                  </div>
                </div>
              )}

              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={productFormData.featured || false}
                  onChange={(e) => setProductFormData({...productFormData, featured: e.target.checked})}
                  className="w-4 h-4"
                />
                <label className="text-sm text-gray-700">Producto destacado</label>
              </div>

              <div className="flex gap-3 pt-4">
                <button
                  type="button"
                  onClick={() => setShowCreateProductModal(false)}
                  className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="flex-1 bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded-lg"
                >
                  Crear Producto
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Editar Producto - Similar estructura, adaptado */}
      {showEditProductModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b border-gray-200 flex justify-between items-center">
              <h2 className="text-2xl font-bold text-gray-900">Editar Producto</h2>
              <button
                onClick={() => setShowEditProductModal(false)}
                className="text-gray-400 hover:text-gray-600"
              >
                <X className="w-6 h-6" />
              </button>
            </div>

            <form onSubmit={handleEditProduct} className="p-6 space-y-4">
              {/* Similar al formulario de crear, pero sin albumId (no editable) */}
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    SKU *
                  </label>
                  <input
                    type="text"
                    required
                    value={productFormData.sku || ''}
                    onChange={(e) => setProductFormData({...productFormData, sku: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Categoría *
                  </label>
                  <select
                    required
                    value={productFormData.categoryId || ''}
                    onChange={(e) => setProductFormData({...productFormData, categoryId: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Seleccionar categoría</option>
                    {categories.map((cat: any) => (
                      <option key={cat.id} value={cat.id}>{cat.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Precio *
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    required
                    value={productFormData.price || ''}
                    onChange={(e) => setProductFormData({...productFormData, price: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Stock *
                  </label>
                  <input
                    type="number"
                    required
                    value={productFormData.stockQuantity || 0}
                    onChange={(e) => setProductFormData({...productFormData, stockQuantity: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Proveedor *
                  </label>
                  <select
                    required
                    value={productFormData.providerId || ''}
                    onChange={(e) => setProductFormData({...productFormData, providerId: e.target.value})}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Seleccionar</option>
                    {allProviders.map((prov: any) => (
                      <option key={prov.id} value={prov.id}>
                        {prov.businessName}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {selectedProduct?.productType === 'PHYSICAL' && (
                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Condición</label>
                    <select
                      value={productFormData.conditionType || 'NEW'}
                      onChange={(e) => setProductFormData({...productFormData, conditionType: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="NEW">Nuevo</option>
                      <option value="USED_LIKE_NEW">Usado - Como Nuevo</option>
                      <option value="USED_GOOD">Usado - Buen Estado</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Tamaño</label>
                    <select
                      value={productFormData.vinylSize || ''}
                      onChange={(e) => setProductFormData({...productFormData, vinylSize: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="7_INCH">7"</option>
                      <option value="10_INCH">10"</option>
                      <option value="12_INCH">12"</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Velocidad</label>
                    <select
                      value={productFormData.vinylSpeed || ''}
                      onChange={(e) => setProductFormData({...productFormData, vinylSpeed: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="33_RPM">33 RPM</option>
                      <option value="45_RPM">45 RPM</option>
                    </select>
                  </div>
                </div>
              )}

              {selectedProduct?.productType === 'DIGITAL' && (
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Formato</label>
                    <select
                      value={productFormData.fileFormat || ''}
                      onChange={(e) => setProductFormData({...productFormData, fileFormat: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Seleccionar</option>
                      <option value="MP3">MP3</option>
                      <option value="FLAC">FLAC</option>
                      <option value="WAV">WAV</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Tamaño (MB)</label>
                    <input
                      type="number"
                      step="0.1"
                      value={productFormData.fileSizeMB || ''}
                      onChange={(e) => setProductFormData({...productFormData, fileSizeMB: e.target.value})}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg"
                    />
                  </div>
                </div>
              )}

              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={productFormData.featured || false}
                  onChange={(e) => setProductFormData({...productFormData, featured: e.target.checked})}
                  className="w-4 h-4"
                />
                <label className="text-sm text-gray-700">Producto destacado</label>
              </div>

              <div className="flex gap-3 pt-4">
                <button
                  type="button"
                  onClick={() => setShowEditProductModal(false)}
                  className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="flex-1 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg"
                >
                  Actualizar Producto
                </button>
              </div>
            </form>
          </div>
        </div>
      )}